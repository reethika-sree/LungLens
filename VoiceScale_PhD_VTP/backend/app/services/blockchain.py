"""
LungLens — Ethereum / Web3 Record Integrity Anchoring Service
Anchors SHA-256 content hashes & non-PII metadata commitments ONLY.
Never writes names, phone numbers, transcripts, or raw clinical identifiers on-chain.
Supports real EVM RPC anchoring via Web3.py when WEB3_RPC_URL + WEB3_PRIVATE_KEY + WEB3_CONTRACT_ADDRESS
are set, and deterministic cryptographic commitment ledger in local/offline development.
"""

import hashlib
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from app.core.config import get_settings
from app.db.database import blockchain_records_col

logger = logging.getLogger("lunglens.blockchain")

try:
    from web3 import Web3
    from eth_account import Account
    from eth_account.messages import encode_defunct
    WEB3_AVAILABLE = True
except ImportError:
    Web3 = None
    Account = None
    encode_defunct = None
    WEB3_AVAILABLE = False


# Minimal ABI matching backend/contracts/LungLensRecordRegistry.sol
REGISTRY_ABI = [
    {
        "inputs": [
            {"internalType": "bytes32", "name": "recordKey", "type": "bytes32"},
            {"internalType": "bytes32", "name": "contentHash", "type": "bytes32"},
            {"internalType": "string", "name": "reportType", "type": "string"},
        ],
        "name": "anchorRecord",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [
            {"internalType": "bytes32", "name": "recordKey", "type": "bytes32"},
            {"internalType": "bytes32", "name": "expectedHash", "type": "bytes32"},
        ],
        "name": "verifyRecordHash",
        "outputs": [{"internalType": "bool", "name": "", "type": "bool"}],
        "stateMutability": "view",
        "type": "function",
    },
]


def compute_non_pii_digest(record: Dict[str, Any]) -> Dict[str, str]:
    """Build deterministic SHA-256 digest using strictly de-identified clinical summary fields."""
    deidentified_payload = {
        "record_id":     record.get("record_id"),
        "tb_risk_score": record.get("tb_risk_score"),
        "tb_risk_level": record.get("tb_risk_level"),
        "priority":      record.get("priority"),
        "status":        record.get("status"),
        "l2_referred":   bool(record.get("l2_referred")),
        "l2_pdf_sha256": (
            hashlib.sha256(str(record.get("l2_pdf_data")).encode("utf-8")).hexdigest()
            if record.get("l2_pdf_data") else None
        ),
        "ml_model":      record.get("ml_model"),
    }
    canonical = json.dumps(deidentified_payload, sort_keys=True, separators=(",", ":"))
    sha256_hex = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    record_key_hex = hashlib.sha256(f"lunglens:{record.get('record_id', '')}".encode("utf-8")).hexdigest()
    return {
        "content_hash": "0x" + sha256_hex,
        "record_key":   "0x" + record_key_hex,
    }


def get_blockchain_status() -> Dict[str, Any]:
    s = get_settings()
    rpc = bool(s.WEB3_RPC_URL.strip())
    contract = bool(s.WEB3_CONTRACT_ADDRESS.strip())
    key = bool(s.WEB3_PRIVATE_KEY.strip())
    return {
        "web3_installed":     WEB3_AVAILABLE,
        "rpc_configured":     rpc,
        "contract_configured": contract,
        "signer_configured":  key,
        "chain_id":           s.WEB3_CHAIN_ID,
        "mode":               "evm_rpc" if (WEB3_AVAILABLE and rpc and contract and key) else "local_cryptographic_ledger",
        "contract_file":      "contracts/LungLensRecordRegistry.sol",
        "pii_on_chain":       False,
    }


async def anchor_record_hash(record: Dict[str, Any], report_type: str = "l1_l2_triage") -> Dict[str, Any]:
    """Anchor SHA-256 content commitment to EVM RPC (if configured) or cryptographic ledger."""
    s = get_settings()
    digests = compute_non_pii_digest(record)
    content_hash = digests["content_hash"]
    record_key = digests["record_key"]
    now = datetime.utcnow()

    mode = "local_cryptographic_ledger"
    tx_hash = None
    block_number = None
    signer_address = None
    signature = None
    network_error = None

    if WEB3_AVAILABLE and s.WEB3_RPC_URL.strip() and s.WEB3_CONTRACT_ADDRESS.strip() and s.WEB3_PRIVATE_KEY.strip():
        try:
            w3 = Web3(Web3.HTTPProvider(s.WEB3_RPC_URL.strip(), request_kwargs={"timeout": 15}))
            if w3.is_connected():
                acct = Account.from_key(s.WEB3_PRIVATE_KEY.strip())
                signer_address = acct.address
                contract = w3.eth.contract(
                    address=Web3.to_checksum_address(s.WEB3_CONTRACT_ADDRESS.strip()),
                    abi=REGISTRY_ABI,
                )
                nonce = w3.eth.get_transaction_count(acct.address)
                tx = contract.functions.anchorRecord(
                    bytes.fromhex(record_key[2:]),
                    bytes.fromhex(content_hash[2:]),
                    report_type,
                ).build_transaction({
                    "from": acct.address,
                    "nonce": nonce,
                    "chainId": s.WEB3_CHAIN_ID,
                    "gas": 160000,
                })
                signed_tx = w3.eth.account.sign_transaction(tx, s.WEB3_PRIVATE_KEY.strip())
                sent = w3.eth.send_raw_transaction(signed_tx.raw_transaction)
                tx_hash = sent.hex()
                mode = "evm_rpc"
            else:
                network_error = "Web3 provider did not respond to ping"
        except Exception as e:
            network_error = str(e)
            logger.warning("On-chain Web3 anchor failed (%s); falling back to local cryptographic ledger", e)

    if mode != "evm_rpc":
        # Generate deterministic EIP-191 signed commitment for tamper-evidence offline
        dev_key = hashlib.sha256(f"{s.JWT_SECRET_KEY}:lunglens-anchor".encode("utf-8")).hexdigest()
        if WEB3_AVAILABLE and Account is not None:
            acct = Account.from_key("0x" + dev_key)
            signer_address = acct.address
            msg = encode_defunct(text=f"{record_key}:{content_hash}:{report_type}")
            signed_msg = Account.sign_message(msg, private_key="0x" + dev_key)
            signature = signed_msg.signature.hex()
        tx_hash = "0x" + hashlib.sha256(f"{record_key}:{content_hash}:{now.isoformat()}".encode("utf-8")).hexdigest()

    anchor_doc = {
        "record_id":     record.get("record_id"),
        "record_key":    record_key,
        "content_hash":  content_hash,
        "report_type":   report_type,
        "mode":          mode,
        "tx_hash":       tx_hash,
        "block_number":  block_number,
        "signer":        signer_address,
        "signature":     signature,
        "chain_id":      s.WEB3_CHAIN_ID if mode == "evm_rpc" else None,
        "network_error": network_error,
        "pii_stored":    False,
        "anchored_at":   now,
    }
    await blockchain_records_col().insert_one(dict(anchor_doc))
    anchor_doc["anchored_at"] = now.isoformat()
    return anchor_doc


async def verify_record_integrity(record: Dict[str, Any]) -> Dict[str, Any]:
    """Compare current non-PII digest against the latest anchored commitment."""
    rec_id = record.get("record_id")
    current_digests = compute_non_pii_digest(record)
    latest = await blockchain_records_col().find_one(
        {"record_id": rec_id},
        sort=[("anchored_at", -1)],
    )
    if not latest:
        return {
            "record_id":    rec_id,
            "anchored":     False,
            "verified":     False,
            "current_hash": current_digests["content_hash"],
            "message":      "Record has not yet been anchored.",
        }

    latest_clean = {k: v for k, v in latest.items() if k != "_id"}
    if isinstance(latest_clean.get("anchored_at"), datetime):
        latest_clean["anchored_at"] = latest_clean["anchored_at"].isoformat()

    matched = latest_clean.get("content_hash") == current_digests["content_hash"]
    return {
        "record_id":     rec_id,
        "anchored":      True,
        "verified":      matched,
        "current_hash":  current_digests["content_hash"],
        "anchored_hash": latest_clean.get("content_hash"),
        "mode":          latest_clean.get("mode"),
        "tx_hash":       latest_clean.get("tx_hash"),
        "signer":        latest_clean.get("signer"),
        "anchored_at":   latest_clean.get("anchored_at"),
        "pii_stored":    False,
        "message":       "Integrity verified — content hash matches anchor." if matched else "Record modified since last anchor.",
    }
