// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/**
 * @title LungLensRecordRegistry
 * @notice Anchors tamper-evident cryptographic hashes of clinical TB triage
 *         and L2 diagnostic reports. Stores ZERO Protected Health Information (PII/PHI)
 *         or patient identifiers on-chain—only opaque record keys and SHA-256/Keccak commitments.
 */
contract LungLensRecordRegistry {
    struct AnchorEntry {
        bytes32 contentHash;
        string reportType;
        address anchoredBy;
        uint256 timestamp;
        bool exists;
    }

    mapping(bytes32 => AnchorEntry[]) private _anchors;

    event RecordAnchored(
        bytes32 indexed recordKey,
        bytes32 indexed contentHash,
        string reportType,
        address indexed anchoredBy,
        uint256 timestamp
    );

    function anchorRecord(
        bytes32 recordKey,
        bytes32 contentHash,
        string calldata reportType
    ) external {
        require(recordKey != bytes32(0), "Invalid recordKey");
        require(contentHash != bytes32(0), "Invalid contentHash");

        _anchors[recordKey].push(
            AnchorEntry({
                contentHash: contentHash,
                reportType: reportType,
                anchoredBy: msg.sender,
                timestamp: block.timestamp,
                exists: true
            })
        );

        emit RecordAnchored(recordKey, contentHash, reportType, msg.sender, block.timestamp);
    }

    function getAnchorCount(bytes32 recordKey) external view returns (uint256) {
        return _anchors[recordKey].length;
    }

    function getLatestAnchor(bytes32 recordKey)
        external
        view
        returns (
            bytes32 contentHash,
            string memory reportType,
            address anchoredBy,
            uint256 timestamp,
            bool exists
        )
    {
        uint256 len = _anchors[recordKey].length;
        if (len == 0) {
            return (bytes32(0), "", address(0), 0, false);
        }
        AnchorEntry storage entry = _anchors[recordKey][len - 1];
        return (
            entry.contentHash,
            entry.reportType,
            entry.anchoredBy,
            entry.timestamp,
            entry.exists
        );
    }

    function verifyRecordHash(bytes32 recordKey, bytes32 expectedHash) external view returns (bool) {
        uint256 len = _anchors[recordKey].length;
        if (len == 0) return false;
        return _anchors[recordKey][len - 1].contentHash == expectedHash;
    }
}
