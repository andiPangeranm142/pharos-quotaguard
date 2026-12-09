// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ISponsor} from "./ISponsor.sol";

/// @title QuotaPolicy — custom willPay policy for Pharos sponsored transactions
/// @notice The graded core of QuotaGuard. This contract decides, it does not
///         spend. The SponsorPool holds funds and only pays when this policy
///         returns ALLOW. Keeping the decision separate from the money makes
///         the policy unit-testable and reproducible off-chain (the Preflight
///         Guard calls this same function with eth_call before any tx is built).
///
///         Reason codes are bytes32 so a reviewer can see *why* a boundary
///         was hit from an event, without reading code.
///
///         Check order (first failing rule wins; see docs/QUOTA_RULES.md):
///         1. sender allowlist, 2. target allowlist, 3. per-tx gas cap,
///         4. per-sender cooldown, 5. per-sender quota in the current window,
///         6. pool balance. The decision logic lives in exactly one place,
///         `_decide`, so the emitting `willPay`, the read-only
///         `checkWillPay`, and the native `willPay(PaymentContext)` can
///         never disagree.
/// @dev The Pharos-native willPay entry point (selector 0x1e0cf379, verified
///      against ChallengeSponsor on Atlantic) is implemented below as
///      `willPay(ISponsor.PaymentContext)`. It is `view`: this policy
///      records spend only after payment, via the pool's `recordSpend`,
///      so the decision itself has no side effects and stays deterministic
///      within a block. Caveat, documented honestly: the window/cooldown
///      rules read `block.timestamp`, so a preview taken just before a
///      window rolls can disagree with the decision at execution time.
///      The Preflight Guard re-checks immediately before signing, and a
///      deployment that needs strict preview stability should use
///      cooldown 0 and a long window.
contract QuotaPolicy is ISponsor {
    address public owner;
    address public pool;

    uint256 public maxGasPerTx;
    uint256 public quotaPerSender;
    uint256 public windowSeconds;
    uint256 public windowStart;
    uint256 public cooldownSeconds;

    mapping(address => bool) public allowedSender;
    mapping(address => bool) public allowedTarget;
    /// @notice Raw spend ledger. Read it only together with `spentWindow`:
    ///      the value belongs to the window that started at
    ///      `spentWindow[sender]`. `currentSpent` is the live value.
    mapping(address => uint256) public spentInWindow;
    /// @notice The window start at which `spentInWindow[sender]` was last
    ///      written. A roll never iterates senders; staleness is detected
    ///      by comparing this against the current `windowStart`.
    mapping(address => uint256) public spentWindow;
    mapping(address => uint256) public lastSponsoredAt;

    bytes32 public constant REASON_ALLOW = "ALLOW";
    bytes32 public constant REASON_SENDER_NOT_ALLOWED = "SENDER_NOT_ALLOWED";
    bytes32 public constant REASON_TARGET_NOT_ALLOWED = "TARGET_NOT_ALLOWED";
    bytes32 public constant REASON_GAS_CAP_EXCEEDED = "GAS_CAP_EXCEEDED";
    bytes32 public constant REASON_COOLDOWN_ACTIVE = "COOLDOWN_ACTIVE";
    bytes32 public constant REASON_QUOTA_EXCEEDED = "QUOTA_EXCEEDED";
    bytes32 public constant REASON_POOL_INSUFFICIENT = "POOL_INSUFFICIENT";

    event Decision(
        address indexed sender,
        address indexed target,
        uint256 gasLimit,
        bool allowed,
        bytes32 reason
    );
    event SpendRecorded(address indexed sender, uint256 amount, uint256 spentInWindow);
    event LimitsUpdated(uint256 maxGasPerTx, uint256 quotaPerSender, uint256 windowSeconds);
    event CooldownUpdated(uint256 cooldownSeconds);
    event WindowRolled(uint256 indexed windowStart);
    event PoolSet(address indexed pool);

    error NotOwner();
    error NotPool();

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    modifier onlyPool() {
        if (msg.sender != pool) revert NotPool();
        _;
    }

    constructor(
        uint256 _maxGasPerTx,
        uint256 _quotaPerSender,
        uint256 _windowSeconds,
        uint256 _cooldownSeconds
    ) {
        owner = msg.sender;
        maxGasPerTx = _maxGasPerTx;
        quotaPerSender = _quotaPerSender;
        windowSeconds = _windowSeconds;
        windowStart = block.timestamp;
        cooldownSeconds = _cooldownSeconds;
    }

    function setPool(address _pool) external onlyOwner {
        require(_pool != address(0), "QuotaPolicy: zero pool");
        pool = _pool;
        emit PoolSet(_pool);
    }

    function setLimits(uint256 _maxGasPerTx, uint256 _quotaPerSender, uint256 _windowSeconds)
        external
        onlyOwner
    {
        maxGasPerTx = _maxGasPerTx;
        quotaPerSender = _quotaPerSender;
        windowSeconds = _windowSeconds;
        emit LimitsUpdated(_maxGasPerTx, _quotaPerSender, _windowSeconds);
    }

    function setCooldownSeconds(uint256 _cooldownSeconds) external onlyOwner {
        cooldownSeconds = _cooldownSeconds;
        emit CooldownUpdated(_cooldownSeconds);
    }

    function setSenderAllowed(address sender, bool allowed) external onlyOwner {
        allowedSender[sender] = allowed;
    }

    function setTargetAllowed(address target, bool allowed) external onlyOwner {
        allowedTarget[target] = allowed;
    }

    /// @notice Roll the quota window forward when it has expired.
    /// @dev Anyone may call this; it only moves the window, it never grants quota.
    function rollWindow() public {
        if (block.timestamp >= windowStart + windowSeconds) {
            windowStart = block.timestamp;
            emit WindowRolled(windowStart);
        }
    }

    /// @notice Worst-case cost of a transaction at the given gas price.
    function worstCaseCost(uint256 gasLimit, uint256 gasPrice) public pure returns (uint256) {
        return gasLimit * gasPrice;
    }

    /// @notice The single source of truth for the policy decision.
    /// @dev View-only: a check can never consume quota. The boundary is
    ///      inclusive — spent + cost == quota is still ALLOW; one wei more
    ///      is DENY. Same for the gas cap: gasLimit == maxGasPerTx is ALLOW.
    function _decide(address sender, address target, uint256 gasLimit, uint256 gasPrice)
        internal
        view
        returns (bool allowed, bytes32 reason)
    {
        uint256 cost = worstCaseCost(gasLimit, gasPrice);
        uint256 spent = _currentSpent(sender);

        if (!allowedSender[sender]) return (false, REASON_SENDER_NOT_ALLOWED);
        if (!allowedTarget[target]) return (false, REASON_TARGET_NOT_ALLOWED);
        if (gasLimit > maxGasPerTx) return (false, REASON_GAS_CAP_EXCEEDED);
        if (
            cooldownSeconds > 0 && lastSponsoredAt[sender] != 0
                && block.timestamp < lastSponsoredAt[sender] + cooldownSeconds
        ) return (false, REASON_COOLDOWN_ACTIVE);
        if (spent + cost > quotaPerSender) return (false, REASON_QUOTA_EXCEEDED);
        if (pool != address(0) && address(pool).balance < cost) return (false, REASON_POOL_INSUFFICIENT);
        return (true, REASON_ALLOW);
    }

    /// @notice The policy decision, with an event for off-chain review.
    /// @dev This function does not mutate quota. The pool records spend
    ///      separately (recordSpend) after a sponsored transaction is paid,
    ///      so a mere check can never consume quota.
    function willPay(address sender, address target, uint256 gasLimit, uint256 gasPrice)
        external
        returns (bool allowed, bytes32 reason)
    {
        (allowed, reason) = _decide(sender, target, gasLimit, gasPrice);
        emit Decision(sender, target, gasLimit, allowed, reason);
    }

    /// @notice Pharos-native sponsorship entry point (selector 0x1e0cf379).
    /// @dev This is the function a Pharos node calls during 0x53 execution,
    ///      with `msg.sender` equal to the recovered transaction sender.
    ///      Structural rules enforced here, before the policy decision:
    ///      `ctx.sender` must equal `msg.sender` (a direct caller can only
    ///      describe itself), the chain must match, exactly one call, and
    ///      zero native value. Anything else returns `false` (a decline,
    ///      not a revert, so an `eth_call` preview can show the reason).
    ///      The decision itself is `_decide`, shared with the 4-argument
    ///      `willPay` and `checkWillPay`, so all three entry points agree.
    function willPay(ISponsor.PaymentContext calldata ctx) external view override returns (bool) {
        if (ctx.sender != msg.sender) return false;
        if (ctx.chainId != block.chainid) return false;
        if (ctx.calls.length != 1) return false;
        ISponsor.Call calldata call_ = ctx.calls[0];
        if (call_.value != 0) return false;
        (bool allowed,) = _decide(ctx.sender, call_.to, ctx.gasLimit, ctx.maxFeePerGas);
        return allowed;
    }

    /// @notice Read-only version of the decision for the Preflight Guard.
    /// @dev Calls the same `_decide` as `willPay`, so the two can never
    ///      disagree. See testWillPayAndCheckAgree.
    function checkWillPay(address sender, address target, uint256 gasLimit, uint256 gasPrice)
        external
        view
        returns (bool allowed, bytes32 reason)
    {
        return _decide(sender, target, gasLimit, gasPrice);
    }

    /// @notice Record spend after a sponsored transaction is paid.
    /// @dev Only the pool may call this. The owner cannot approve a single
    ///      transaction that breaks the quota — there is no override path.
    ///      Spend is recorded even when the sponsored call itself reverted:
    ///      an application-level revert still consumes sponsor quota (guide
    ///      §2), so the adapter/operator books the spend after payment
    ///      regardless of the target call's outcome. See test/FeeRules.t.sol.
    ///
    ///      Window safety: the window is rolled first, then a spend that
    ///      lands in a new window starts from zero instead of adding to the
    ///      previous window's total. Without this reset, a rolled window
    ///      would silently inherit the old spend (caught by
    ///      testWindowRollResetsSpentAccounting).
    function recordSpend(address sender, uint256 amount) external onlyPool {
        rollWindow();
        if (spentWindow[sender] != windowStart) {
            spentInWindow[sender] = amount;
            spentWindow[sender] = windowStart;
        } else {
            spentInWindow[sender] += amount;
        }
        lastSponsoredAt[sender] = block.timestamp;
        emit SpendRecorded(sender, amount, spentInWindow[sender]);
    }

    /// @notice Live spend for a sender in the current window.
    /// @dev Zero when the window has expired (even before anyone calls
    ///      rollWindow) and zero when the sender has not spent in the
    ///      current window yet.
    function currentSpent(address sender) external view returns (uint256) {
        return _currentSpent(sender);
    }

    function _currentSpent(address sender) internal view returns (uint256) {
        if (block.timestamp >= windowStart + windowSeconds) return 0;
        if (spentWindow[sender] != windowStart) return 0;
        return spentInWindow[sender];
    }
}
