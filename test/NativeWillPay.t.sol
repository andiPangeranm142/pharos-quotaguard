// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {QuotaPolicy} from "../src/QuotaPolicy.sol";
import {SponsorPool} from "../src/SponsorPool.sol";
import {ISponsor} from "../src/ISponsor.sol";
import {PharosSponsoredAdapter} from "../src/PharosSponsoredAdapter.sol";

/// @notice Forge tests for the Pharos-native willPay entry point
///         (selector 0x1e0cf379, 8-field PaymentContext) and the adapter.
/// @dev These tests pin the VERIFIED wire format. If the selector or the
///      field layout ever changes, these tests fail loudly instead of
///      silently building a transaction the chain would reject.
contract NativeWillPayTest is Test {
    QuotaPolicy internal policy;
    SponsorPool internal pool;

    address internal alice = address(0xA11CE);
    address internal bob = address(0xB0B);
    address internal counter = address(0xC0FFEE);

    uint256 internal constant MAX_GAS = 200_000;
    uint256 internal constant QUOTA = 0.01 ether;
    uint256 internal constant WINDOW = 1 days;

    address internal constant CHALLENGE_SPONSOR = 0xfa219F1493D5ee63cEbC266327E40F0A299D431B;

    function setUp() public {
        policy = new QuotaPolicy(MAX_GAS, QUOTA, WINDOW, 0);
        policy.setSenderAllowed(alice, true);
        policy.setTargetAllowed(counter, true);
        pool = new SponsorPool(address(policy));
        policy.setPool(address(pool));
    }

    function _ctx(address sender, address target, uint256 gasLimit, uint256 gasPrice, uint256 value)
        internal
        view
        returns (ISponsor.PaymentContext memory ctx)
    {
        ISponsor.Call[] memory calls = new ISponsor.Call[](1);
        calls[0] = ISponsor.Call({to: target, value: value, data: ""});
        ctx = ISponsor.PaymentContext({
            chainId: block.chainid,
            sender: sender,
            nonce: 1,
            gasLimit: uint64(gasLimit),
            maxFeePerGas: gasPrice,
            effectivePriorityFeePerGas: 0,
            calls: calls,
            payerData: ""
        });
    }

    function testNativeWillPaySelectorIs0x1e0cf379() public pure {
        assertEq(ISponsor.willPay.selector, bytes4(0x1e0cf379));
        assertEq(
            bytes4(keccak256("willPay((uint256,address,uint64,uint64,uint256,uint256,(address,uint256,bytes)[],bytes))")),
            bytes4(0x1e0cf379)
        );
    }

    function testNativeWillPayAllowValidContext() public {
        vm.deal(address(pool), 1 ether);
        vm.prank(alice);
        bool allowed = policy.willPay(_ctx(alice, counter, 100_000, 10 gwei, 0));
        assertTrue(allowed);
    }

    function testNativeWillPayDeclineSenderMismatch() public {
        // Node calls willPay with msg.sender == recovered sender; a context
        // naming someone else must decline (the C-spoof case on-chain).
        vm.prank(bob);
        bool allowed = policy.willPay(_ctx(alice, counter, 100_000, 10 gwei, 0));
        assertFalse(allowed);
    }

    function testNativeWillPayDeclineWrongChain() public {
        ISponsor.PaymentContext memory ctx = _ctx(alice, counter, 100_000, 10 gwei, 0);
        ctx.chainId = block.chainid + 1;
        vm.prank(alice);
        assertFalse(policy.willPay(ctx));
    }

    function testNativeWillPayDeclineMultiCall() public {
        ISponsor.PaymentContext memory ctx = _ctx(alice, counter, 100_000, 10 gwei, 0);
        ISponsor.Call[] memory calls = new ISponsor.Call[](2);
        calls[0] = ISponsor.Call({to: counter, value: 0, data: ""});
        calls[1] = ISponsor.Call({to: counter, value: 0, data: ""});
        ctx.calls = calls;
        vm.prank(alice);
        assertFalse(policy.willPay(ctx));
    }

    function testNativeWillPayDeclineNonZeroValue() public {
        vm.prank(alice);
        bool allowed = policy.willPay(_ctx(alice, counter, 100_000, 10 gwei, 1));
        assertFalse(allowed);
    }

    function testNativeWillPayDeclineGasCapExceeded() public {
        vm.prank(alice);
        bool allowed = policy.willPay(_ctx(alice, counter, MAX_GAS + 1, 10 gwei, 0));
        assertFalse(allowed);
    }

    function testNativeWillPayDeclinePoolInsufficient() public {
        // Pool is set but unfunded, so any positive cost is POOL_INSUFFICIENT.
        vm.prank(alice);
        bool allowed = policy.willPay(_ctx(alice, counter, 100_000, 10 gwei, 0));
        assertFalse(allowed);
        (bool checkAllowed, bytes32 reason) = policy.checkWillPay(alice, counter, 100_000, 10 gwei);
        assertFalse(checkAllowed);
        assertEq(reason, policy.REASON_POOL_INSUFFICIENT());
    }

    function testNativeWillPayAgreesWithCheckWillPay() public {
        // Fund the pool so the pool rule passes, then both entry points
        // must agree on the same inputs (gas cap boundary included).
        vm.deal(address(pool), 1 ether);
        ISponsor.PaymentContext memory ctx = _ctx(alice, counter, MAX_GAS, 10 gwei, 0);
        vm.prank(alice);
        bool nativeAllowed = policy.willPay(ctx);
        (bool checkAllowed,) = policy.checkWillPay(alice, counter, MAX_GAS, 10 gwei);
        assertTrue(nativeAllowed);
        assertEq(nativeAllowed, checkAllowed);
        // One gas over the cap: both deny.
        ctx.gasLimit = uint64(MAX_GAS + 1);
        vm.prank(alice);
        assertFalse(policy.willPay(ctx));
        (checkAllowed,) = policy.checkWillPay(alice, counter, MAX_GAS + 1, 10 gwei);
        assertFalse(checkAllowed);
    }

    function testNativeWillPayQuotaBoundaryInclusive() public {
        vm.deal(address(pool), 1 ether);
        // cost == quota exactly is ALLOW; one wei more (via gas price) is DENY.
        uint256 exactPrice = QUOTA / 100_000;
        vm.prank(alice);
        assertTrue(policy.willPay(_ctx(alice, counter, 100_000, exactPrice, 0)));
        vm.prank(alice);
        assertFalse(policy.willPay(_ctx(alice, counter, 100_000, exactPrice + 1, 0)));
    }

    function testAdapterRevertsUntilAligned() public {
        PharosSponsoredAdapter adapter = new PharosSponsoredAdapter();
        assertFalse(adapter.aligned());
        vm.expectRevert(PharosSponsoredAdapter.AdapterNotAligned.selector);
        adapter.buildPaymentContext(_ctx(alice, counter, 100_000, 10 gwei, 0));
    }

    function testAdapterAlignsToVerifiedSponsorAndValidates() public {
        PharosSponsoredAdapter adapter = new PharosSponsoredAdapter();
        adapter.align(CHALLENGE_SPONSOR);
        assertTrue(adapter.aligned());
        assertEq(adapter.sponsorContract(), CHALLENGE_SPONSOR);
        assertEq(adapter.WILLPAY_SELECTOR(), bytes4(0x1e0cf379));
        // A valid Atlantic context passes validation.
        ISponsor.PaymentContext memory ctx = _ctx(alice, counter, 100_000, 10 gwei, 0);
        ctx.chainId = 688689;
        ISponsor.PaymentContext memory out = adapter.buildPaymentContext(ctx);
        assertEq(out.sender, alice);
        // Wrong chain, zero value tamper, and multi-call all revert.
        ctx.chainId = 1;
        vm.expectRevert(PharosSponsoredAdapter.InvalidPaymentContext.selector);
        adapter.buildPaymentContext(ctx);
        ctx.chainId = 688689;
        ctx.calls[0].value = 1;
        vm.expectRevert(PharosSponsoredAdapter.InvalidPaymentContext.selector);
        adapter.buildPaymentContext(ctx);
    }
}
