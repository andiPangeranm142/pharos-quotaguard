// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ISponsor, ISponsorRegistry} from "./ISponsor.sol";

/// @title FairSharePolicy - starvation-proof campaign gas budgets for Pharos
/// @notice One backend signature gives a user a guaranteed share of a
///         campaign gas budget: no on-chain onboarding transaction, no
///         fresh voucher per transaction, and no other user can spend
///         that user's floor.
///
///         The problem this solves is the one every real gas campaign
///         hits first. A shared pool with per-user caps is first-come
///         first-served: fast users, bots, and one busy hour drain the
///         pool, and the users the campaign was meant to reach arrive to
///         an empty sponsor. A purely per-user allowlist has the opposite
///         failure: somebody must send an on-chain transaction for every
///         user before that user can do anything, and budget parked on
///         users who never show up is budget nobody can use.
///
///         FairShare splits a campaign budget into two layers with
///         different promises, and states both promises in wei:
///
///         - A guaranteed floor per enrolled sender. The floor is tracked
///           in slots keyed only by that sender, the campaign admits a
///           bounded number of senders, and `floorWei * maxSenders` is
///           the most the floors can ever reserve together. Nothing any
///           other sender does can reduce an enrolled sender's remaining
///           floor. That is a no-starvation guarantee, not a cap.
///         - A shared surplus for the users who actually show up, spread
///           over buckets keyed by sender, as many as the campaign size
///           honestly needs, so the common pool does
///           not serialize the whole campaign into one storage slot, with
///           a per-sender surplus cap on top so one sender cannot drain
///           even its own bucket.
///
///         A transaction is charged to the floor first and only the part
///         above the remaining floor touches the surplus, so a single
///         call can straddle the two layers exactly.
///
///         Admission is a standing budget voucher, signed off-chain by the
///         campaign's own backend key and carried in `ctx.payerData`. It
///         binds the campaign, the sender, one target, one selector, the
///         campaign epoch, the revocation generation, a voucher id, and
///         gas and fee ceilings. It stays valid for the whole epoch until
///         the budget, the transaction count, a revocation, or the epoch
///         itself ends it, so the backend signs once per user per epoch
///         and the user never waits for a per-transaction voucher.
///
///         Determinism is the constraint that shapes every choice here.
///         There is no clock anywhere in this contract, so a voucher
///         cannot expire by wall time: expiry is the campaign epoch,
///         mass revocation is a generation counter, and single-voucher
///         revocation is a storage flag. The decision reads the signed
///         context, immutables, and this contract's own storage, plus one
///         call to the ecrecover precompile at a fixed gas allowance.
///         That precompile is a pure function of its input, which is why
///         it is the single external call the decision is allowed, and
///         the determinism check in scripts/ proves it is the only one.
///         No registry read, no balance, no block data, no gas reading.
///
///         An approval reserves the whole worst case,
///         `gasLimit * maxFeePerGas`, inside `willPay`. Pharos keeps that
///         write when the target later reverts, so a reverting sponsored
///         call still consumes budget. Declines return false and write
///         nothing, including for malformed vouchers: payerData is parsed
///         by hand with masks, never decoded in a way that can revert.
///
///         Write set, stated honestly. A floor-only approval for an
///         enrolled sender writes only that sender's slots, so senders
///         stay parallel. Drawing surplus also writes one bucket slot. The first approval of an epoch also increments
///         the campaign enrollment counter, once per sender per epoch.
/// @dev Trust model. The campaign signer is the team's backend key: it can
///      admit senders up to `maxSenders` and revoke its own campaign, but
///      it cannot raise any budget, move locked funds, or touch another
///      campaign, because every amount it can promise was fixed on-chain
///      by the owner at creation. The owner holds the registry lifecycle,
///      the pause switch, and campaign creation. Registry solvency is not
///      rechecked in willPay: SponsorRegistry owns the locked balance and
///      water-level admission, and `campaignCommitment` tells the operator
///      exactly how much worst-case reservation a campaign can create, so
///      the lock can be sized against a number instead of a hope.
contract FairSharePolicy is ISponsor {
    struct Campaign {
        address signer;
        bool active;
        uint256 epoch;
        uint256 generation;
        uint256 floorWei;
        uint256 surplusPerBucketWei;
        uint256 surplusPerSenderWei;
        uint256 maxSenders;
        uint256 enrolled;
        uint256 maxTransactionsPerSender;
        uint256 bucketCount;
    }

    /// @dev Packed on purpose: willPay runs on the transaction's own gas,
    ///      and a first approval pays for every cold slot it writes. Usage
    ///      is two slots and a bucket is one, which is why campaign amounts
    ///      are bounded to 128 bits at creation, far above any gas budget
    ///      that will ever exist.
    struct Usage {
        uint64 epoch;
        uint64 transactions;
        uint128 floorSpentWei;
        uint128 surplusSpentWei;
    }

    struct Bucket {
        uint64 epoch;
        uint128 spentWei;
    }

    /// @dev The voucher as parsed out of payerData. Nine words of voucher,
    ///      then r, s, and v: twelve words, 384 bytes, exactly.
    struct Voucher {
        uint256 campaignId;
        address sender;
        address target;
        bytes4 selector;
        uint256 epoch;
        uint256 generation;
        uint256 voucherId;
        uint256 maxGasLimit;
        uint256 maxFeePerGas;
    }

    struct Evaluation {
        bool allowed;
        bytes32 reason;
        uint256 upfrontCostWei;
        uint256 fromFloorWei;
        uint256 fromSurplusWei;
        uint256 floorRemainingWei;
        uint256 surplusSenderRemainingWei;
        uint256 surplusBucketRemainingWei;
        uint256 transactions;
        bool enrolled;
        uint256 bucket;
    }

    uint256 public constant MAX_BUCKETS = 64;
    uint256 public constant PAYER_DATA_LENGTH = 384;

    bytes32 public constant VOUCHER_TYPEHASH = keccak256(
        "BudgetVoucher(uint256 campaignId,address sender,address target,bytes4 selector,uint256 epoch,uint256 generation,uint256 voucherId,uint256 maxGasLimit,uint256 maxFeePerGas)"
    );
    /// @dev Half the secp256k1 group order. A signature above this is the
    ///      malleable twin of a valid one and is refused outright.
    uint256 internal constant SECP256K1_HALF_ORDER =
        0x7FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF5D576E7357A4501DDFE92F46681B20A0;

    ISponsorRegistry public immutable registry;
    uint256 public immutable expectedChainId;
    bytes32 public immutable domainSeparator;

    address public owner;
    address public pendingOwner;
    bool public paused;
    uint256 public maxGasLimitPerTx;
    uint256 public maxUpfrontCostPerTx;
    uint256 public campaignCount;

    mapping(uint256 => Campaign) public campaigns;
    mapping(uint256 => mapping(address => Usage)) private _usage;
    mapping(uint256 => mapping(uint256 => Bucket)) private _buckets;
    mapping(uint256 => mapping(address => mapping(uint256 => bool))) public voucherRevoked;

    bytes32 public constant REASON_ALLOW = "ALLOW";
    bytes32 public constant REASON_PAUSED = "PAUSED";
    bytes32 public constant REASON_SENDER_MISMATCH = "SENDER_MISMATCH";
    bytes32 public constant REASON_WRONG_CHAIN = "WRONG_CHAIN";
    bytes32 public constant REASON_NOT_SINGLE_CALL = "NOT_SINGLE_CALL";
    bytes32 public constant REASON_NONZERO_VALUE = "NONZERO_VALUE";
    bytes32 public constant REASON_DATA_TOO_SHORT = "DATA_TOO_SHORT";
    bytes32 public constant REASON_VOUCHER_MALFORMED = "VOUCHER_MALFORMED";
    bytes32 public constant REASON_CAMPAIGN_UNKNOWN = "CAMPAIGN_UNKNOWN";
    bytes32 public constant REASON_CAMPAIGN_INACTIVE = "CAMPAIGN_INACTIVE";
    bytes32 public constant REASON_VOUCHER_SENDER = "VOUCHER_SENDER_MISMATCH";
    bytes32 public constant REASON_VOUCHER_TARGET = "VOUCHER_TARGET_MISMATCH";
    bytes32 public constant REASON_VOUCHER_SELECTOR = "VOUCHER_SELECTOR_MISMATCH";
    bytes32 public constant REASON_VOUCHER_EPOCH = "VOUCHER_EPOCH_STALE";
    bytes32 public constant REASON_VOUCHER_GENERATION = "VOUCHER_GENERATION_STALE";
    bytes32 public constant REASON_VOUCHER_REVOKED = "VOUCHER_REVOKED";
    bytes32 public constant REASON_VOUCHER_SIGNATURE = "VOUCHER_SIGNATURE_INVALID";
    bytes32 public constant REASON_CAMPAIGN_FULL = "CAMPAIGN_FULL";
    bytes32 public constant REASON_GAS_LIMIT_ZERO = "GAS_LIMIT_ZERO";
    bytes32 public constant REASON_GAS_CAP_EXCEEDED = "GAS_CAP_EXCEEDED";
    bytes32 public constant REASON_VOUCHER_GAS_CEILING = "VOUCHER_GAS_CEILING";
    bytes32 public constant REASON_ZERO_MAX_FEE = "ZERO_MAX_FEE";
    bytes32 public constant REASON_VOUCHER_FEE_CEILING = "VOUCHER_FEE_CEILING";
    bytes32 public constant REASON_COST_OVERFLOW = "COST_OVERFLOW";
    bytes32 public constant REASON_TX_COST_CAP_EXCEEDED = "TX_COST_CAP_EXCEEDED";
    bytes32 public constant REASON_TX_COUNT_EXCEEDED = "TX_COUNT_EXCEEDED";
    bytes32 public constant REASON_SURPLUS_SENDER_CAP = "SURPLUS_SENDER_CAP";
    bytes32 public constant REASON_SURPLUS_BUCKET_EMPTY = "SURPLUS_BUCKET_EMPTY";

    event CampaignCreated(
        uint256 indexed campaignId,
        address indexed signer,
        uint256 floorWei,
        uint256 surplusPerBucketWei,
        uint256 surplusPerSenderWei,
        uint256 maxSenders,
        uint256 maxTransactionsPerSender,
        uint256 bucketCount
    );
    event SenderEnrolled(uint256 indexed campaignId, address indexed sender, uint256 epoch, uint256 enrolled);
    event BudgetReserved(
        uint256 indexed campaignId,
        address indexed sender,
        address indexed target,
        bytes4 selector,
        uint256 epoch,
        uint256 upfrontCostWei,
        uint256 fromFloorWei,
        uint256 fromSurplusWei,
        uint256 transactions
    );
    event CampaignEpochAdvanced(uint256 indexed campaignId, uint256 indexed epoch);
    event CampaignGenerationBumped(uint256 indexed campaignId, uint256 indexed generation);
    event VoucherRevoked(uint256 indexed campaignId, address indexed sender, uint256 indexed voucherId);
    event CampaignActiveSet(uint256 indexed campaignId, bool active);
    event CampaignSignerSet(uint256 indexed campaignId, address indexed signer, uint256 generation);
    event LimitsSet(uint256 maxGasLimitPerTx, uint256 maxUpfrontCostPerTx);
    event PausedSet(bool paused);
    event OwnershipTransferStarted(address indexed owner, address indexed pendingOwner);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);
    event VaultMaxGasPriceSet(uint256 priceWei);
    event VaultLocked(uint256 amountWei);
    event VaultExitRequested(uint256 amountWei);
    event VaultExitClaimed(uint256 amountWei);
    event Swept(address indexed to, uint256 amountWei);

    error OnlyOwner();
    error OnlyPendingOwner();
    error OnlyOwnerOrCampaignSigner();
    error ZeroAddress();
    error InvalidLimits();
    error InvalidCampaign();
    error UnknownCampaign();
    error NothingLocked();
    error TransferFailed();

    modifier onlyOwner() {
        if (msg.sender != owner) revert OnlyOwner();
        _;
    }

    /// @notice Deploys paused. Create campaigns, set the registry cap,
    ///         secure the lock, and only then unpause.
    /// @dev The domain separator is built from the configured chain id and
    ///      this address, once, so the decision path never reads the chain
    ///      id opcode and a voucher can never be replayed against another
    ///      deployment or another chain.
    constructor(address registry_, uint256 expectedChainId_, uint256 maxGasLimitPerTx_, uint256 maxUpfrontCostPerTx_) {
        if (registry_ == address(0)) revert ZeroAddress();
        if (expectedChainId_ == 0 || maxGasLimitPerTx_ == 0 || maxUpfrontCostPerTx_ == 0) {
            revert InvalidLimits();
        }
        registry = ISponsorRegistry(registry_);
        expectedChainId = expectedChainId_;
        owner = msg.sender;
        paused = true;
        maxGasLimitPerTx = maxGasLimitPerTx_;
        maxUpfrontCostPerTx = maxUpfrontCostPerTx_;
        domainSeparator = keccak256(
            abi.encode(
                keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
                keccak256("QuotaGuard FairShare"),
                keccak256("fairshare"),
                expectedChainId_,
                address(this)
            )
        );
    }

    // ------------------------------------------------------------------
    // Sponsorship decision
    // ------------------------------------------------------------------

    /// @inheritdoc ISponsor
    /// @dev Returns false rather than reverting for every policy decline,
    ///      malformed vouchers included.
    function willPay(ISponsor.PaymentContext calldata ctx) external override returns (bool) {
        (Voucher memory voucher, Evaluation memory result) = _evaluate(ctx);
        if (!result.allowed) return false;

        Campaign storage campaign = campaigns[voucher.campaignId];
        if (!result.enrolled) {
            campaign.enrolled += 1;
            emit SenderEnrolled(voucher.campaignId, msg.sender, campaign.epoch, campaign.enrolled);
        }

        Usage memory usage = _currentUsage(voucher.campaignId, msg.sender, campaign.epoch);
        usage.epoch = uint64(campaign.epoch);
        usage.floorSpentWei += uint128(result.fromFloorWei);
        usage.surplusSpentWei += uint128(result.fromSurplusWei);
        usage.transactions += 1;
        _usage[voucher.campaignId][msg.sender] = usage;

        if (result.fromSurplusWei != 0) {
            Bucket memory bucket = _currentBucket(voucher.campaignId, result.bucket, campaign.epoch);
            bucket.epoch = uint64(campaign.epoch);
            bucket.spentWei += uint128(result.fromSurplusWei);
            _buckets[voucher.campaignId][result.bucket] = bucket;
        }

        emit BudgetReserved(
            voucher.campaignId,
            msg.sender,
            voucher.target,
            voucher.selector,
            campaign.epoch,
            result.upfrontCostWei,
            result.fromFloorWei,
            result.fromSurplusWei,
            usage.transactions
        );
        return true;
    }

    /// @notice Reason-coded dry run of exactly the same decision used by
    ///         `willPay`. Call it with eth_call from the real sender.
    /// @return allowed Whether the current state would approve the context.
    /// @return reason ALLOW or the first failing rule.
    /// @return upfrontCostWei Worst-case reservation when it can be computed.
    /// @return fromFloorWei Part of the cost the guaranteed floor would pay.
    /// @return fromSurplusWei Part of the cost the shared surplus would pay.
    /// @return floorRemainingWei Guaranteed floor left before this call.
    /// @return surplusSenderRemainingWei This sender's surplus cap left.
    /// @return surplusBucketRemainingWei This sender's bucket left.
    /// @return transactions Approvals already used in the campaign epoch.
    /// @return enrolled Whether the sender already holds a floor this epoch.
    function preview(ISponsor.PaymentContext calldata ctx)
        external
        view
        returns (
            bool allowed,
            bytes32 reason,
            uint256 upfrontCostWei,
            uint256 fromFloorWei,
            uint256 fromSurplusWei,
            uint256 floorRemainingWei,
            uint256 surplusSenderRemainingWei,
            uint256 surplusBucketRemainingWei,
            uint256 transactions,
            bool enrolled
        )
    {
        (, Evaluation memory r) = _evaluate(ctx);
        return (
            r.allowed,
            r.reason,
            r.upfrontCostWei,
            r.fromFloorWei,
            r.fromSurplusWei,
            r.floorRemainingWei,
            r.surplusSenderRemainingWei,
            r.surplusBucketRemainingWei,
            r.transactions,
            r.enrolled
        );
    }

    /// @dev Single decision source for willPay and preview. Boundaries are
    ///      inclusive everywhere: equality passes, one unit more fails.
    function _evaluate(ISponsor.PaymentContext calldata ctx)
        internal
        view
        returns (Voucher memory voucher, Evaluation memory result)
    {
        if (paused) return (voucher, _decline(result, REASON_PAUSED));
        if (ctx.sender != msg.sender) return (voucher, _decline(result, REASON_SENDER_MISMATCH));
        if (ctx.chainId != expectedChainId) return (voucher, _decline(result, REASON_WRONG_CHAIN));
        if (ctx.calls.length != 1) return (voucher, _decline(result, REASON_NOT_SINGLE_CALL));

        ISponsor.Call calldata call_ = ctx.calls[0];
        if (call_.value != 0) return (voucher, _decline(result, REASON_NONZERO_VALUE));
        if (call_.data.length < 4) return (voucher, _decline(result, REASON_DATA_TOO_SHORT));
        if (ctx.payerData.length != PAYER_DATA_LENGTH) {
            return (voucher, _decline(result, REASON_VOUCHER_MALFORMED));
        }

        uint256 r;
        uint256 s;
        uint256 v;
        (voucher, r, s, v) = _parseVoucher(ctx.payerData);

        if (voucher.campaignId == 0 || voucher.campaignId > campaignCount) {
            return (voucher, _decline(result, REASON_CAMPAIGN_UNKNOWN));
        }
        Campaign memory campaign = campaigns[voucher.campaignId];
        if (!campaign.active) return (voucher, _decline(result, REASON_CAMPAIGN_INACTIVE));
        if (voucher.sender != msg.sender) return (voucher, _decline(result, REASON_VOUCHER_SENDER));
        if (voucher.target != call_.to) return (voucher, _decline(result, REASON_VOUCHER_TARGET));
        if (voucher.selector != bytes4(call_.data[:4])) {
            return (voucher, _decline(result, REASON_VOUCHER_SELECTOR));
        }
        if (voucher.epoch != campaign.epoch) return (voucher, _decline(result, REASON_VOUCHER_EPOCH));
        if (voucher.generation != campaign.generation) {
            return (voucher, _decline(result, REASON_VOUCHER_GENERATION));
        }
        if (voucherRevoked[voucher.campaignId][msg.sender][voucher.voucherId]) {
            return (voucher, _decline(result, REASON_VOUCHER_REVOKED));
        }
        if (_recoverSigner(_voucherDigest(voucher), v, r, s) != campaign.signer) {
            return (voucher, _decline(result, REASON_VOUCHER_SIGNATURE));
        }

        Usage memory usage = _currentUsage(voucher.campaignId, msg.sender, campaign.epoch);
        result.enrolled = uint256(usage.epoch) == campaign.epoch;
        result.transactions = usage.transactions;
        result.bucket = bucketOf(voucher.campaignId, msg.sender);
        Bucket memory bucket = _currentBucket(voucher.campaignId, result.bucket, campaign.epoch);
        result.floorRemainingWei = _remaining(campaign.floorWei, usage.floorSpentWei);
        result.surplusSenderRemainingWei = _remaining(campaign.surplusPerSenderWei, usage.surplusSpentWei);
        result.surplusBucketRemainingWei = _remaining(campaign.surplusPerBucketWei, bucket.spentWei);

        if (!result.enrolled && campaign.enrolled >= campaign.maxSenders) {
            return (voucher, _decline(result, REASON_CAMPAIGN_FULL));
        }

        uint256 gasLimit = uint256(ctx.gasLimit);
        if (gasLimit == 0) return (voucher, _decline(result, REASON_GAS_LIMIT_ZERO));
        if (gasLimit > maxGasLimitPerTx) return (voucher, _decline(result, REASON_GAS_CAP_EXCEEDED));
        if (gasLimit > voucher.maxGasLimit) return (voucher, _decline(result, REASON_VOUCHER_GAS_CEILING));
        if (ctx.maxFeePerGas == 0) return (voucher, _decline(result, REASON_ZERO_MAX_FEE));
        if (ctx.maxFeePerGas > voucher.maxFeePerGas) {
            return (voucher, _decline(result, REASON_VOUCHER_FEE_CEILING));
        }
        if (gasLimit > type(uint256).max / ctx.maxFeePerGas) {
            return (voucher, _decline(result, REASON_COST_OVERFLOW));
        }

        result.upfrontCostWei = gasLimit * ctx.maxFeePerGas;
        if (result.upfrontCostWei > maxUpfrontCostPerTx) {
            return (voucher, _decline(result, REASON_TX_COST_CAP_EXCEEDED));
        }
        if (result.transactions >= campaign.maxTransactionsPerSender) {
            return (voucher, _decline(result, REASON_TX_COUNT_EXCEEDED));
        }

        // Floor first, surplus only for the part above it. The whole call
        // is sponsored or none of it is: a short surplus never turns into
        // a partial reservation.
        result.fromFloorWei =
            result.upfrontCostWei < result.floorRemainingWei ? result.upfrontCostWei : result.floorRemainingWei;
        result.fromSurplusWei = result.upfrontCostWei - result.fromFloorWei;
        if (result.fromSurplusWei > result.surplusSenderRemainingWei) {
            return (voucher, _decline(result, REASON_SURPLUS_SENDER_CAP));
        }
        if (result.fromSurplusWei > result.surplusBucketRemainingWei) {
            return (voucher, _decline(result, REASON_SURPLUS_BUCKET_EMPTY));
        }

        result.allowed = true;
        result.reason = REASON_ALLOW;
    }

    function _decline(Evaluation memory result, bytes32 reason) internal pure returns (Evaluation memory) {
        result.allowed = false;
        result.reason = reason;
        return result;
    }

    function _remaining(uint256 cap, uint256 spent) internal pure returns (uint256) {
        return cap > spent ? cap - spent : 0;
    }

    /// @dev Twelve 32-byte words, masked by hand. Garbage in the padding of
    ///      an address or selector word changes the parsed voucher, so it
    ///      changes the digest and the signature stops matching; it can
    ///      never make this function revert.
    function _parseVoucher(bytes calldata data)
        internal
        pure
        returns (Voucher memory voucher, uint256 r, uint256 s, uint256 v)
    {
        voucher.campaignId = uint256(bytes32(data[0:32]));
        voucher.sender = address(uint160(uint256(bytes32(data[32:64]))));
        voucher.target = address(uint160(uint256(bytes32(data[64:96]))));
        voucher.selector = bytes4(bytes32(data[96:128]));
        voucher.epoch = uint256(bytes32(data[128:160]));
        voucher.generation = uint256(bytes32(data[160:192]));
        voucher.voucherId = uint256(bytes32(data[192:224]));
        voucher.maxGasLimit = uint256(bytes32(data[224:256]));
        voucher.maxFeePerGas = uint256(bytes32(data[256:288]));
        r = uint256(bytes32(data[288:320]));
        s = uint256(bytes32(data[320:352]));
        v = uint256(bytes32(data[352:384]));
    }

    function _voucherDigest(Voucher memory voucher) internal view returns (bytes32) {
        bytes32 structHash = keccak256(
            abi.encode(
                VOUCHER_TYPEHASH,
                voucher.campaignId,
                voucher.sender,
                voucher.target,
                voucher.selector,
                voucher.epoch,
                voucher.generation,
                voucher.voucherId,
                voucher.maxGasLimit,
                voucher.maxFeePerGas
            )
        );
        return keccak256(abi.encodePacked("\x19\x01", domainSeparator, structHash));
    }

    /// @notice The exact digest a campaign backend signs for a voucher.
    ///         Exposed so any team can check its own encoder against the
    ///         contract instead of trusting a library.
    function voucherDigest(
        uint256 campaignId,
        address sender,
        address target,
        bytes4 selector,
        uint256 epoch,
        uint256 generation,
        uint256 voucherId,
        uint256 maxGasLimit,
        uint256 maxFeePerGas
    ) external view returns (bytes32) {
        return _voucherDigest(
            Voucher(campaignId, sender, target, selector, epoch, generation, voucherId, maxGasLimit, maxFeePerGas)
        );
    }

    /// @dev The one external call in the decision: the ecrecover precompile
    ///      at 0x01, a pure function of its input, at a fixed gas allowance
    ///      so the decision never reads the gas opcode either. Malleable
    ///      high-s signatures and non-canonical v are refused before it.
    function _recoverSigner(bytes32 digest, uint256 v, uint256 r, uint256 s) internal view returns (address signer) {
        if (v != 27 && v != 28) return address(0);
        if (r == 0 || s == 0 || s > SECP256K1_HALF_ORDER) return address(0);
        assembly {
            let ptr := mload(0x40)
            mstore(ptr, digest)
            mstore(add(ptr, 0x20), v)
            mstore(add(ptr, 0x40), r)
            mstore(add(ptr, 0x60), s)
            let ok := staticcall(10000, 0x01, ptr, 0x80, ptr, 0x20)
            if and(ok, eq(returndatasize(), 0x20)) { signer := mload(ptr) }
        }
    }

    function _currentUsage(uint256 campaignId, address sender, uint256 epoch)
        internal
        view
        returns (Usage memory usage)
    {
        usage = _usage[campaignId][sender];
        if (uint256(usage.epoch) != epoch) return Usage(0, 0, 0, 0);
    }

    function _currentBucket(uint256 campaignId, uint256 bucket, uint256 epoch)
        internal
        view
        returns (Bucket memory state)
    {
        state = _buckets[campaignId][bucket];
        if (uint256(state.epoch) != epoch) return Bucket(0, 0);
    }

    /// @notice Which surplus bucket a sender draws from. A four-person
    ///         campaign runs one bucket and a ten-thousand-person campaign
    ///         runs sixty-four, because buckets exist to keep senders
    ///         parallel, not to multiply a small budget on paper.
    function bucketOf(uint256 campaignId, address sender) public view returns (uint256) {
        uint256 count = campaigns[campaignId].bucketCount;
        if (count == 0) return 0;
        return uint256(keccak256(abi.encode(campaignId, sender))) % count;
    }

    /// @notice Current-epoch standing of one sender in one campaign.
    function usageOf(uint256 campaignId, address sender)
        external
        view
        returns (
            uint256 epoch,
            bool enrolled,
            uint256 floorSpentWei,
            uint256 floorRemainingWei,
            uint256 surplusSpentWei,
            uint256 transactions,
            uint256 bucket,
            uint256 surplusBucketRemainingWei
        )
    {
        Campaign memory campaign = campaigns[campaignId];
        Usage memory usage = _currentUsage(campaignId, sender, campaign.epoch);
        bucket = bucketOf(campaignId, sender);
        Bucket memory state = _currentBucket(campaignId, bucket, campaign.epoch);
        return (
            campaign.epoch,
            campaign.epoch != 0 && uint256(usage.epoch) == campaign.epoch,
            usage.floorSpentWei,
            _remaining(campaign.floorWei, usage.floorSpentWei),
            usage.surplusSpentWei,
            usage.transactions,
            bucket,
            _remaining(campaign.surplusPerBucketWei, state.spentWei)
        );
    }

    /// @notice The most worst-case reservation one campaign epoch can ever
    ///         create, split into the part that is promised and the part
    ///         that is shared. Size the registry lock against this.
    function campaignCommitment(uint256 campaignId)
        external
        view
        returns (uint256 guaranteedWei, uint256 surplusWei, uint256 totalWei)
    {
        Campaign memory campaign = campaigns[campaignId];
        guaranteedWei = campaign.floorWei * campaign.maxSenders;
        surplusWei = campaign.surplusPerBucketWei * campaign.bucketCount;
        totalWei = guaranteedWei + surplusWei;
    }

    // ------------------------------------------------------------------
    // Campaign administration
    // ------------------------------------------------------------------

    /// @notice Creates a campaign with every amount fixed on-chain. The
    ///         backend signer can admit and revoke inside these numbers;
    ///         it can never widen them.
    /// @dev A surplus per sender above half a bucket is refused. That one
    ///      inequality is what makes the fairness claim a property of the
    ///      contract instead of a property of careful configuration: no
    ///      campaign this contract will create lets one sender take even
    ///      half of a bucket, so a bucket can never be drained alone.
    function createCampaign(
        address signer,
        uint256 floorWei,
        uint256 surplusPerBucketWei,
        uint256 surplusPerSenderWei,
        uint256 maxSenders,
        uint256 maxTransactionsPerSender,
        uint256 bucketCount
    ) external onlyOwner returns (uint256 campaignId) {
        if (signer == address(0)) revert ZeroAddress();
        if (
            floorWei == 0 || maxSenders == 0 || maxTransactionsPerSender == 0
                || surplusPerSenderWei > surplusPerBucketWei / 2 || bucketCount == 0 || bucketCount > MAX_BUCKETS || floorWei > type(uint128).max
                || surplusPerBucketWei > type(uint128).max || maxTransactionsPerSender > type(uint64).max
        ) revert InvalidCampaign();
        // Checked here so campaignCommitment can never overflow later.
        uint256 total = floorWei * maxSenders + surplusPerBucketWei * bucketCount;
        if (total == 0) revert InvalidCampaign();

        campaignId = ++campaignCount;
        campaigns[campaignId] = Campaign({
            signer: signer,
            active: true,
            epoch: 1,
            generation: 1,
            floorWei: floorWei,
            surplusPerBucketWei: surplusPerBucketWei,
            surplusPerSenderWei: surplusPerSenderWei,
            maxSenders: maxSenders,
            enrolled: 0,
            maxTransactionsPerSender: maxTransactionsPerSender,
            bucketCount: bucketCount
        });
        emit CampaignCreated(
            campaignId, signer, floorWei, surplusPerBucketWei, surplusPerSenderWei, maxSenders, maxTransactionsPerSender,
            bucketCount
        );
    }

    function _campaignOrRevert(uint256 campaignId) internal view returns (Campaign storage campaign) {
        if (campaignId == 0 || campaignId > campaignCount) revert UnknownCampaign();
        campaign = campaigns[campaignId];
    }

    function _onlyOwnerOrSigner(uint256 campaignId) internal view returns (Campaign storage campaign) {
        campaign = _campaignOrRevert(campaignId);
        if (msg.sender != owner && msg.sender != campaign.signer) revert OnlyOwnerOrCampaignSigner();
    }

    /// @notice Starts a fresh epoch: every floor, bucket, count, and
    ///         enrollment resets lazily, and every voucher signed for the
    ///         old epoch stops working. This is voucher expiry without a
    ///         clock.
    function advanceCampaignEpoch(uint256 campaignId) external returns (uint256) {
        Campaign storage campaign = _onlyOwnerOrSigner(campaignId);
        campaign.epoch += 1;
        campaign.enrolled = 0;
        emit CampaignEpochAdvanced(campaignId, campaign.epoch);
        return campaign.epoch;
    }

    /// @notice Revokes every voucher of a campaign at once, in one
    ///         transaction, without touching budgets or usage. The backend
    ///         reissues at the new generation to whoever should continue.
    function bumpCampaignGeneration(uint256 campaignId) external returns (uint256) {
        Campaign storage campaign = _onlyOwnerOrSigner(campaignId);
        campaign.generation += 1;
        emit CampaignGenerationBumped(campaignId, campaign.generation);
        return campaign.generation;
    }

    /// @notice Revokes one voucher id for one sender. A replacement voucher
    ///         under a new id keeps the sender's spent budget spent, so
    ///         revocation can never be used to refill a floor.
    function revokeVoucher(uint256 campaignId, address sender, uint256 voucherId) external {
        _onlyOwnerOrSigner(campaignId);
        voucherRevoked[campaignId][sender][voucherId] = true;
        emit VoucherRevoked(campaignId, sender, voucherId);
    }

    function setCampaignActive(uint256 campaignId, bool active) external onlyOwner {
        Campaign storage campaign = _campaignOrRevert(campaignId);
        campaign.active = active;
        emit CampaignActiveSet(campaignId, active);
    }

    /// @notice Rotates the backend key and bumps the generation in the same
    ///         transaction, so no voucher from the old key survives the
    ///         rotation even if it was signed minutes earlier.
    function setCampaignSigner(uint256 campaignId, address signer) external onlyOwner {
        if (signer == address(0)) revert ZeroAddress();
        Campaign storage campaign = _campaignOrRevert(campaignId);
        campaign.signer = signer;
        campaign.generation += 1;
        emit CampaignSignerSet(campaignId, signer, campaign.generation);
    }

    function setLimits(uint256 maxGasLimitPerTx_, uint256 maxUpfrontCostPerTx_) external onlyOwner {
        if (maxGasLimitPerTx_ == 0 || maxUpfrontCostPerTx_ == 0) revert InvalidLimits();
        maxGasLimitPerTx = maxGasLimitPerTx_;
        maxUpfrontCostPerTx = maxUpfrontCostPerTx_;
        emit LimitsSet(maxGasLimitPerTx_, maxUpfrontCostPerTx_);
    }

    function setPaused(bool paused_) external onlyOwner {
        paused = paused_;
        emit PausedSet(paused_);
    }

    function transferOwnership(address newOwner) external onlyOwner {
        if (newOwner == address(0)) revert ZeroAddress();
        pendingOwner = newOwner;
        emit OwnershipTransferStarted(owner, newOwner);
    }

    function acceptOwnership() external {
        if (msg.sender != pendingOwner) revert OnlyPendingOwner();
        address previousOwner = owner;
        owner = msg.sender;
        pendingOwner = address(0);
        emit OwnershipTransferred(previousOwner, msg.sender);
    }

    // ------------------------------------------------------------------
    // SponsorRegistry lifecycle
    // ------------------------------------------------------------------

    /// @notice Sets this sponsor's registry gas-price cap. Call before any
    ///         lock; raising the cap also raises the water level.
    function setVaultMaxGasPrice(uint256 priceWei) external onlyOwner {
        if (priceWei == 0) revert InvalidLimits();
        registry.setMaxGasPrice(priceWei);
        emit VaultMaxGasPriceSet(priceWei);
    }

    /// @notice Locks the owner's native funds for this sponsor. An organizer
    ///         can also fund the same payer directly through
    ///         `SponsorRegistry.lockFor(address(this))`.
    function fundAndLock() external payable onlyOwner {
        if (msg.value == 0) revert InvalidLimits();
        registry.lockFor{value: msg.value}(address(this));
        emit VaultLocked(msg.value);
    }

    function lockedBalance() external view returns (uint256) {
        return registry.lockedBalanceOf(address(this));
    }

    function vaultStatus()
        external
        view
        returns (
            uint256 lockedWei,
            uint256 maxGasPriceWei,
            uint256 pendingExitWei,
            uint256 exitReadyBlock,
            uint256 withdrawDelayBlocks
        )
    {
        lockedWei = registry.lockedBalanceOf(address(this));
        maxGasPriceWei = registry.maxGasPriceOf(address(this));
        (pendingExitWei, exitReadyBlock) = registry.withdrawalOf(address(this));
        withdrawDelayBlocks = registry.getWithdrawDelayBlocks();
    }

    /// @notice Starts the registry's full-exit path with the exact locked
    ///         amount, leaving no remainder behind.
    function requestVaultExit() external onlyOwner {
        uint256 amount = registry.lockedBalanceOf(address(this));
        if (amount == 0) revert NothingLocked();
        registry.withdraw(amount);
        emit VaultExitRequested(amount);
    }

    /// @notice Claims a matured exit and immediately forwards every native
    ///         wei held by this contract to the owner.
    function claimVaultExit() external onlyOwner {
        registry.claim();
        uint256 amount = address(this).balance;
        _sweep(payable(owner));
        emit VaultExitClaimed(amount);
    }

    /// @notice Recovers native funds sent directly to the policy.
    function sweep(address payable to) external onlyOwner {
        if (to == address(0)) revert ZeroAddress();
        _sweep(to);
    }

    function _sweep(address payable to) internal {
        uint256 amount = address(this).balance;
        if (amount == 0) return;
        (bool ok,) = to.call{value: amount}("");
        if (!ok) revert TransferFailed();
        emit Swept(to, amount);
    }

    /// @dev Required for SponsorRegistry claims and direct native transfers.
    receive() external payable {}
}
