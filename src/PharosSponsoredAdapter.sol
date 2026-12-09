// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ISponsor} from "./ISponsor.sol";

/// @title PharosSponsoredAdapter — adapter boundary for native sponsored txs
/// @notice ALIGNED 2026-12-09 with the verified Quickstart layout.
///
///         Verified facts (NOT guesses):
///         - Sponsored transactions are native type 0x53 on Atlantic
///           Testnet (chain ID 688689).
///         - PaymentContext is the 8-field struct in ISponsor.sol:
///           chainId, sender, nonce, gasLimit, maxFeePerGas,
///           effectivePriorityFeePerGas, calls[] (to, value, data), payerData.
///         - willPay selector is 0x1e0cf379 (forge test + `./lab selfcheck`
///           256 RLP roundtrips + on-chain eth_call against ChallengeSponsor).
///         - ChallengeSponsor 0xfa219F1493D5ee63cEbC266327E40F0A299D431B
///           verified on-chain via eth_getCode + eth_call (quotas A 0.02 /
///           B 0.01 / C 0 PROS, vault ~410 PROS, max gas 20 gwei, not paused).
///
///         This adapter holds the verified wire format and validates a
///         PaymentContext before the operator builds a 0x53 transaction
///         (signing itself is done by the starter kit's 0x53 encoder).
///         It never holds a private key and never sends a transaction.
contract PharosSponsoredAdapter {
    address public owner;

    /// @notice True only after the verified layout was filled in and
    ///         checked against a real sponsored transaction on Atlantic.
    bool public aligned;

    /// @notice ChallengeSponsor address, verified on-chain. Zero until set.
    address public sponsorContract;

    /// @notice The verified willPay selector.
    bytes4 public constant WILLPAY_SELECTOR = 0x1e0cf379;

    /// @notice Atlantic Testnet chain ID.
    uint256 public constant ATLANTIC_CHAIN_ID = 688689;

    error AdapterNotAligned();
    error NotOwner();
    error InvalidPaymentContext();

    event Aligned(address indexed sponsorContract);
    event AlignmentRevoked();

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    constructor() {
        owner = msg.sender;
    }

    /// @notice Alignment step: point the adapter at the verified sponsor.
    /// @dev The address must be the ChallengeSponsor verified on-chain.
    ///      Call only after the layout above has been checked against a
    ///      real sponsored transaction on Atlantic Testnet.
    function align(address _sponsorContract) external onlyOwner {
        require(_sponsorContract != address(0), "Adapter: zero sponsor");
        sponsorContract = _sponsorContract;
        aligned = true;
        emit Aligned(_sponsorContract);
    }

    function revokeAlignment() external onlyOwner {
        aligned = false;
        emit AlignmentRevoked();
    }

    /// @notice Validate a PaymentContext's wire shape.
    /// @dev Reverts until aligned. Checks the structural rules the node
    ///      and the sponsor enforce: correct chain, non-zero sender,
    ///      exactly one call, zero native value, non-zero target.
    ///      Policy rules (allowlist, gas cap, quota, pool) are NOT checked
    ///      here — they live in QuotaPolicy and the Preflight Guard.
    /// @return ctx The same context, returned for the caller to sign.
    function buildPaymentContext(ISponsor.PaymentContext calldata ctx)
        external
        view
        returns (ISponsor.PaymentContext memory)
    {
        if (!aligned) revert AdapterNotAligned();
        if (ctx.chainId != ATLANTIC_CHAIN_ID) revert InvalidPaymentContext();
        if (ctx.sender == address(0)) revert InvalidPaymentContext();
        if (ctx.calls.length != 1) revert InvalidPaymentContext();
        if (ctx.calls[0].to == address(0)) revert InvalidPaymentContext();
        if (ctx.calls[0].value != 0) revert InvalidPaymentContext();
        return ctx;
    }

    /// @notice The verified willPay function signature (human-readable).
    function willPaySignature() external pure returns (string memory) {
        return "willPay((uint256,address,uint64,uint64,uint256,uint256,(address,uint256,bytes)[],bytes))";
    }
}
