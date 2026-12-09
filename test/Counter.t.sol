// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {Counter} from "../src/Counter.sol";

/// @notice Foundry tests for Counter, the minimal target of the gasless app.
/// @dev The Counter is deliberately trivial: if it misbehaves, the evidence
///      is ambiguous. These tests pin its behaviour, including the deliberate
///      revert path used for the fee-rule evidence (E6).
contract CounterTest is Test {
    Counter internal counter;

    function setUp() public {
        counter = new Counter();
    }

    function testPingIncrements() public {
        counter.ping();
        assertEq(counter.count(), 1);
        counter.ping();
        assertEq(counter.count(), 2);
    }

    function testPingOrRevertFalseIncrements() public {
        counter.pingOrRevert(false);
        assertEq(counter.count(), 1);
    }

    function testPingOrRevertTrueReverts() public {
        vm.expectRevert("Counter: deliberate revert for fee-rule evidence");
        counter.pingOrRevert(true);
        assertEq(counter.count(), 0, "a reverted ping must not change state");
    }
}
