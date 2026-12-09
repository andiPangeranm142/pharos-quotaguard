// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {QuotaPolicy} from "./QuotaPolicy.sol";

/// @title SponsorPool — accounting and reserve for sponsored gas
/// @notice Holds test PHRS and records how much of each sender's quota has
///         been spent. It only records spend when the QuotaPolicy has
///         returned ALLOW for that transaction.
///
/// @dev Honest boundary: on Pharos, the gas itself is paid at protocol level
///      by a native sponsored transaction (type 0x53). This contract does
///      not pretend to pay gas at protocol level. It is the reserve and the
///      accounting ledger the sponsor draws on, and the adapter
///      (PharosSponsoredAdapter.sol) is where the protocol-level payment is
///      wired once the Quickstart supplies the sponsor contract. Until that
///      wiring exists, this pool tracks quota; it does not move gas money.
contract SponsorPool {
    address public owner;
    QuotaPolicy public policy;

    event Funded(address indexed from, uint256 amount, uint256 balance);
    event SpendRecorded(address indexed sender, uint256 amount);
    event PolicySet(address indexed policy);
    event Withdrawn(address indexed to, uint256 amount, uint256 balance);

    error NotOwner();
    error NotPolicy();

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    constructor(address policyAddress) {
        owner = msg.sender;
        policy = QuotaPolicy(policyAddress);
        emit PolicySet(policyAddress);
    }

    receive() external payable {
        emit Funded(msg.sender, msg.value, address(this).balance);
    }

    function setPolicy(address policyAddress) external onlyOwner {
        policy = QuotaPolicy(policyAddress);
        emit PolicySet(policyAddress);
    }

    /// @notice Explicit funding step. Never funded inside a deploy script.
    function fund() external payable onlyOwner {
        emit Funded(msg.sender, msg.value, address(this).balance);
    }

    /// @notice Owner-only reclaim of test funds (testnet cleanup).
    /// @dev This moves funds out of the pool; it cannot approve a
    ///      transaction that breaks the quota — approval lives in the
    ///      policy, not here.
    function withdraw(address to, uint256 amount) external onlyOwner {
        require(to != address(0), "SponsorPool: zero recipient");
        require(amount <= address(this).balance, "SponsorPool: insufficient balance");
        (bool ok,) = to.call{value: amount}("");
        require(ok, "SponsorPool: transfer failed");
        emit Withdrawn(to, amount, address(this).balance);
    }

    /// @notice Record spend after a sponsored transaction is paid.
    /// @dev Called by the adapter after the protocol confirms payment.
    ///      The policy itself enforces the quota; this function only books it.
    function recordSpend(address sender, uint256 amount) external {
        if (msg.sender != address(policy) && msg.sender != owner) revert NotPolicy();
        policy.recordSpend(sender, amount);
        emit SpendRecorded(sender, amount);
    }

    /// @notice Remaining quota for a sender in the current window.
    /// @dev Reads the policy's live `currentSpent`, never the raw ledger:
    ///      the raw mapping can still hold a previous window's total.
    function remainingQuota(address sender) external view returns (uint256) {
        uint256 quota = policy.quotaPerSender();
        uint256 spent = policy.currentSpent(sender);
        return spent >= quota ? 0 : quota - spent;
    }

    /// @notice Amount a sender has spent in the current window (0 after expiry).
    /// @dev Passthrough for the monitor: one call instead of reading the
    ///      policy mapping and the window fields separately.
    function spentInWindow(address sender) external view returns (uint256) {
        return policy.currentSpent(sender);
    }

    /// @notice Window and limit snapshot for the monitor and the app.
    /// @return _windowStart start of the current window (unix seconds)
    /// @return _windowSeconds length of a window in seconds
    /// @return _quotaPerSender quota per sender per window, in wei
    /// @return _maxGasPerTx per-transaction gas cap
    /// @return _cooldownSeconds minimum seconds between two sponsored txs
    ///         from the same sender (0 = no cooldown)
    function windowInfo()
        external
        view
        returns (
            uint256 _windowStart,
            uint256 _windowSeconds,
            uint256 _quotaPerSender,
            uint256 _maxGasPerTx,
            uint256 _cooldownSeconds
        )
    {
        return (
            policy.windowStart(),
            policy.windowSeconds(),
            policy.quotaPerSender(),
            policy.maxGasPerTx(),
            policy.cooldownSeconds()
        );
    }
}
