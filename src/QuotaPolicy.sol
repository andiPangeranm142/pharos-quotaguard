// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ISponsor, ISponsorRegistry} from "./ISponsor.sol";

/// @title QuotaPolicy - deterministic, registry-wired willPay policy for Pharos
/// @notice QuotaGuard decides sponsorship from the signed 0x53 context and
///         this contract's own storage only. The decision path reads no
///         clock, no block number or hash, no native balance, and makes no
///         external call, so every node reaches the same answer for the
///         same state and context.
///
///         Policy surface:
///         - explicit sender allowlist with a separate budget and
///           transaction-count limit for every sender;
///         - multiple target contracts, each with its own selector list;
///         - per-transaction gas cap and worst-case fee cap;
///         - owner-advanced epochs with lazy per-sender reset;
///         - pause switch and reason-coded preview;
///         - full SponsorRegistry lifecycle: cap, lock, status, full exit,
///           delayed claim, and a payable receive path.
///
///         An approval reserves the whole worst case,
///         `gasLimit * maxFeePerGas`, inside `willPay`. Pharos keeps that
///         write when the target later reverts, so a reverting sponsored
///         call still consumes quota. Only slots keyed by the sender are
///         written, preserving parallelism between different senders.
/// @dev Deliberate trade-offs versus a wall-clock design: quotas no longer
///      refill by themselves and there is no time-based spacing between
///      transactions. The owner advances an epoch when a new allowance
///      period should begin, while the per-epoch transaction count bounds
///      burst volume. Registry solvency is also not rechecked in willPay:
///      SponsorRegistry owns the locked balance and water-level admission,
///      and reading it here would add an external, balance-dependent input
///      to the decision.
contract QuotaPolicy is ISponsor {
    struct SenderRule {
        bool allowed;
        uint256 budgetWei;
        uint256 maxTransactions;
    }

    struct SenderUsage {
        uint256 epoch;
        uint256 spentWei;
        uint256 transactions;
    }

    struct Evaluation {
        bool allowed;
        bytes32 reason;
        uint256 upfrontCostWei;
        uint256 spentWei;
        uint256 transactions;
    }

    ISponsorRegistry public immutable registry;
    uint256 public immutable expectedChainId;

    address public owner;
    address public pendingOwner;
    bool public paused;
    uint256 public currentEpoch;
    uint256 public maxGasLimitPerTx;
    uint256 public maxUpfrontCostPerTx;

    mapping(address => SenderRule) public senderRules;
    mapping(address => SenderUsage) private _usage;
    mapping(address => bool) public allowedTarget;
    mapping(address => mapping(bytes4 => bool)) public allowedSelector;

    bytes32 public constant REASON_ALLOW = "ALLOW";
    bytes32 public constant REASON_PAUSED = "PAUSED";
    bytes32 public constant REASON_SENDER_MISMATCH = "SENDER_MISMATCH";
    bytes32 public constant REASON_WRONG_CHAIN = "WRONG_CHAIN";
    bytes32 public constant REASON_NOT_SINGLE_CALL = "NOT_SINGLE_CALL";
    bytes32 public constant REASON_NONZERO_VALUE = "NONZERO_VALUE";
    bytes32 public constant REASON_SENDER_NOT_ALLOWED = "SENDER_NOT_ALLOWED";
    bytes32 public constant REASON_TARGET_NOT_ALLOWED = "TARGET_NOT_ALLOWED";
    bytes32 public constant REASON_DATA_TOO_SHORT = "DATA_TOO_SHORT";
    bytes32 public constant REASON_SELECTOR_NOT_ALLOWED = "SELECTOR_NOT_ALLOWED";
    bytes32 public constant REASON_GAS_LIMIT_ZERO = "GAS_LIMIT_ZERO";
    bytes32 public constant REASON_GAS_CAP_EXCEEDED = "GAS_CAP_EXCEEDED";
    bytes32 public constant REASON_ZERO_MAX_FEE = "ZERO_MAX_FEE";
    bytes32 public constant REASON_COST_OVERFLOW = "COST_OVERFLOW";
    bytes32 public constant REASON_TX_COST_CAP_EXCEEDED = "TX_COST_CAP_EXCEEDED";
    bytes32 public constant REASON_TX_COUNT_EXCEEDED = "TX_COUNT_EXCEEDED";
    bytes32 public constant REASON_QUOTA_EXCEEDED = "QUOTA_EXCEEDED";

    event QuotaReserved(
        address indexed sender,
        address indexed target,
        bytes4 indexed selector,
        uint256 epoch,
        uint256 upfrontCostWei,
        uint256 spentWei,
        uint256 transactions
    );
    event SenderRuleSet(address indexed sender, bool allowed, uint256 budgetWei, uint256 maxTransactions);
    event TargetAllowedSet(address indexed target, bool allowed);
    event SelectorAllowedSet(address indexed target, bytes4 indexed selector, bool allowed);
    event LimitsSet(uint256 maxGasLimitPerTx, uint256 maxUpfrontCostPerTx);
    event EpochAdvanced(uint256 indexed epoch);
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
    error ZeroAddress();
    error InvalidLimits();
    error InvalidSenderRule();
    error NothingLocked();
    error TransferFailed();

    modifier onlyOwner() {
        if (msg.sender != owner) revert OnlyOwner();
        _;
    }

    /// @notice Deploys paused. Configure rules, set the registry cap, secure
    ///         the lock, and only then unpause.
    constructor(address registry_, uint256 expectedChainId_, uint256 maxGasLimitPerTx_, uint256 maxUpfrontCostPerTx_) {
        if (registry_ == address(0)) revert ZeroAddress();
        if (expectedChainId_ == 0 || maxGasLimitPerTx_ == 0 || maxUpfrontCostPerTx_ == 0) {
            revert InvalidLimits();
        }
        registry = ISponsorRegistry(registry_);
        expectedChainId = expectedChainId_;
        owner = msg.sender;
        paused = true;
        currentEpoch = 1;
        maxGasLimitPerTx = maxGasLimitPerTx_;
        maxUpfrontCostPerTx = maxUpfrontCostPerTx_;
    }

    // ------------------------------------------------------------------
    // Sponsorship decision
    // ------------------------------------------------------------------

    /// @inheritdoc ISponsor
    /// @dev Returns false rather than reverting for every policy decline.
    ///      On approval it writes only `_usage[msg.sender]`; the event is
    ///      metering data and does not join the storage write set.
    function willPay(ISponsor.PaymentContext calldata ctx) external override returns (bool) {
        Evaluation memory result = _evaluate(ctx);
        if (!result.allowed) return false;

        uint256 newSpent = result.spentWei + result.upfrontCostWei;
        uint256 newTransactions = result.transactions + 1;
        _usage[msg.sender] = SenderUsage({epoch: currentEpoch, spentWei: newSpent, transactions: newTransactions});

        ISponsor.Call calldata call_ = ctx.calls[0];
        emit QuotaReserved(
            msg.sender, call_.to, bytes4(call_.data[:4]), currentEpoch, result.upfrontCostWei, newSpent, newTransactions
        );
        return true;
    }

    /// @notice Reason-coded dry run of exactly the same decision used by
    ///         `willPay`. Call it with eth_call from the real sender.
    /// @return allowed Whether the current state would approve the context.
    /// @return reason ALLOW or the first failing rule.
    /// @return upfrontCostWei Worst-case reservation when it can be computed.
    /// @return spentWei Sender spend already reserved in the current epoch.
    /// @return remainingWei Budget still available before this transaction.
    /// @return transactions Sender approvals already used in this epoch.
    function preview(ISponsor.PaymentContext calldata ctx)
        external
        view
        returns (
            bool allowed,
            bytes32 reason,
            uint256 upfrontCostWei,
            uint256 spentWei,
            uint256 remainingWei,
            uint256 transactions
        )
    {
        Evaluation memory result = _evaluate(ctx);
        uint256 budget = senderRules[ctx.sender].budgetWei;
        remainingWei = budget > result.spentWei ? budget - result.spentWei : 0;
        return
            (result.allowed, result.reason, result.upfrontCostWei, result.spentWei, remainingWei, result.transactions);
    }

    /// @dev Single decision source for willPay and preview. Inputs are the
    ///      context, msg.sender, immutables, and this contract's storage.
    ///      Boundaries are inclusive: equality passes, one unit more fails.
    function _evaluate(ISponsor.PaymentContext calldata ctx) internal view returns (Evaluation memory result) {
        (result.spentWei, result.transactions) = _currentUsage(ctx.sender);

        if (paused) return _decline(result, REASON_PAUSED);
        if (ctx.sender != msg.sender) return _decline(result, REASON_SENDER_MISMATCH);
        if (ctx.chainId != expectedChainId) return _decline(result, REASON_WRONG_CHAIN);
        if (ctx.calls.length != 1) return _decline(result, REASON_NOT_SINGLE_CALL);

        ISponsor.Call calldata call_ = ctx.calls[0];
        if (call_.value != 0) return _decline(result, REASON_NONZERO_VALUE);

        SenderRule memory rule = senderRules[msg.sender];
        if (!rule.allowed) return _decline(result, REASON_SENDER_NOT_ALLOWED);
        if (!allowedTarget[call_.to]) return _decline(result, REASON_TARGET_NOT_ALLOWED);
        if (call_.data.length < 4) return _decline(result, REASON_DATA_TOO_SHORT);
        if (!allowedSelector[call_.to][bytes4(call_.data[:4])]) {
            return _decline(result, REASON_SELECTOR_NOT_ALLOWED);
        }

        uint256 gasLimit = uint256(ctx.gasLimit);
        if (gasLimit == 0) return _decline(result, REASON_GAS_LIMIT_ZERO);
        if (gasLimit > maxGasLimitPerTx) return _decline(result, REASON_GAS_CAP_EXCEEDED);
        if (ctx.maxFeePerGas == 0) return _decline(result, REASON_ZERO_MAX_FEE);
        if (gasLimit > type(uint256).max / ctx.maxFeePerGas) {
            return _decline(result, REASON_COST_OVERFLOW);
        }

        result.upfrontCostWei = gasLimit * ctx.maxFeePerGas;
        if (result.upfrontCostWei > maxUpfrontCostPerTx) {
            return _decline(result, REASON_TX_COST_CAP_EXCEEDED);
        }
        if (result.transactions >= rule.maxTransactions) {
            return _decline(result, REASON_TX_COUNT_EXCEEDED);
        }
        // Written as a subtraction so a lowered budget or large reservation
        // can never overflow into an approval.
        if (result.spentWei > rule.budgetWei || result.upfrontCostWei > rule.budgetWei - result.spentWei) {
            return _decline(result, REASON_QUOTA_EXCEEDED);
        }

        result.allowed = true;
        result.reason = REASON_ALLOW;
    }

    function _decline(Evaluation memory result, bytes32 reason) internal pure returns (Evaluation memory) {
        result.allowed = false;
        result.reason = reason;
        return result;
    }

    function _currentUsage(address sender) internal view returns (uint256 spentWei, uint256 transactions) {
        SenderUsage memory usage = _usage[sender];
        if (usage.epoch != currentEpoch) return (0, 0);
        return (usage.spentWei, usage.transactions);
    }

    /// @notice Current-epoch usage without forcing a storage reset.
    function usageOf(address sender)
        external
        view
        returns (uint256 epoch, uint256 spentWei, uint256 remainingWei, uint256 transactions)
    {
        (spentWei, transactions) = _currentUsage(sender);
        uint256 budget = senderRules[sender].budgetWei;
        remainingWei = budget > spentWei ? budget - spentWei : 0;
        return (currentEpoch, spentWei, remainingWei, transactions);
    }

    // ------------------------------------------------------------------
    // Policy administration
    // ------------------------------------------------------------------

    /// @notice Sets one sender's rule. Spend is stored separately, so
    ///         repeating a configuration call cannot restore used quota.
    function setSenderRule(address sender, bool allowed, uint256 budgetWei, uint256 maxTransactions)
        external
        onlyOwner
    {
        if (sender == address(0)) revert ZeroAddress();
        if (allowed && (budgetWei == 0 || maxTransactions == 0)) revert InvalidSenderRule();
        senderRules[sender] = SenderRule(allowed, budgetWei, maxTransactions);
        emit SenderRuleSet(sender, allowed, budgetWei, maxTransactions);
    }

    function setTargetAllowed(address target, bool allowed) external onlyOwner {
        if (target == address(0)) revert ZeroAddress();
        allowedTarget[target] = allowed;
        emit TargetAllowedSet(target, allowed);
    }

    function setSelectorAllowed(address target, bytes4 selector, bool allowed) external onlyOwner {
        if (target == address(0)) revert ZeroAddress();
        allowedSelector[target][selector] = allowed;
        emit SelectorAllowedSet(target, selector, allowed);
    }

    function setLimits(uint256 maxGasLimitPerTx_, uint256 maxUpfrontCostPerTx_) external onlyOwner {
        if (maxGasLimitPerTx_ == 0 || maxUpfrontCostPerTx_ == 0) revert InvalidLimits();
        maxGasLimitPerTx = maxGasLimitPerTx_;
        maxUpfrontCostPerTx = maxUpfrontCostPerTx_;
        emit LimitsSet(maxGasLimitPerTx_, maxUpfrontCostPerTx_);
    }

    /// @notice Starts a fresh allowance epoch for every sender in O(1).
    /// @dev Old usage remains in storage but is ignored because its epoch
    ///      differs. The next approval overwrites only that sender's slots.
    function advanceEpoch() external onlyOwner returns (uint256) {
        currentEpoch += 1;
        emit EpochAdvanced(currentEpoch);
        return currentEpoch;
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
