// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title Counter — minimal target contract for the gasless app
/// @notice One action, unambiguous success: increment the counter and emit
///         an event. The revert path exists only to demonstrate the guide's
///         fee rule that an application-level revert still consumes quota.
contract Counter {
    uint256 public count;

    event Pinged(address indexed sender, uint256 indexed count);
    event RevertDemonstrated(address indexed sender);

    function ping() external {
        count += 1;
        emit Pinged(msg.sender, count);
    }

    function pingOrRevert(bool shouldRevert) external {
        if (shouldRevert) {
            emit RevertDemonstrated(msg.sender);
            revert("Counter: deliberate revert for fee-rule evidence");
        }
        count += 1;
        emit Pinged(msg.sender, count);
    }
}
