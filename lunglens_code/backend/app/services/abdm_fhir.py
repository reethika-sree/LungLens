"""
LungLens — ABDM / ABHA & HL7 FHIR R4 Serialization Service
Generates standards-aligned FHIR R4 Bundles (Composition, Patient, Observations, DiagnosticReport)
and manages ABHA ID linking with explicit boundary separation between ABDM Sandbox Gateway
credentials vs offline validation/simulation mode.
"""

import re
import uuid
import httpx
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional

from app.core.config import get_settings

logger = logging.getLogger("lunglens.abdm_fhir")

_ABHA_RE = re.compile(r"^(?:\d{14}|\d{2}-\d{4}-\d{4}-\d{4})$")


def validate_abha_format(abha_number: str) -> str:
    cleaned = re.sub(r"\s+", "", (abha_number or "").strip())
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) == 14:
        return f"{digits[:2]}-{digits[2:6]}-{digits[6:10]}-{digits[10:14]}"
    return ""


def get_abdm_status() -> Dict[str, Any]:
    s = get_settings()
    creds = bool(s.ABDM_CLIENT_ID.strip() and s.ABDM_CLIENT_SECRET.strip())
    return {
        "gateway_url":        s.ABDM_BASE_URL,
        "facility_id":        s.ABDM_FACILITY_ID,
        "credentials_set":    creds,
        "mode":               "abdm_sandbox_gateway" if creds else "offline_fhir_serializer_and_mock_consent",
        "fhir_version":       "R4 (4.0.1)",
    }


async def link_abha_identity(
    record_id: str,
    phone: str,
    abha_number: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Attempt ABDM sandbox gateway token check if credentials exist;
    otherwise run offline ABHA format verification & mock consent artifact creation.
    """
    s = get_settings()
    now = datetime.utcnow().isoformat()
    formatted_abha = validate_abha_format(abha_number or "")
    if not formatted_abha:
        # Derive deterministic sandbox test ABHA format if doctor only supplied phone
        seed_digits = re.sub(r"\D", "", phone or "")[-10:].rjust(10, "9")
        formatted_abha = f"91-{seed_digits[:4]}-{seed_digits[4:8]}-{seed_digits[8:10]}00"

    gateway_status = "not_configured_using_mock_sandbox"
    if s.ABDM_CLIENT_ID.strip() and s.ABDM_CLIENT_SECRET.strip():
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{s.ABDM_BASE_URL.rstrip('/')}/v0.5/sessions",
                    json={"clientId": s.ABDM_CLIENT_ID, "clientSecret": s.ABDM_CLIENT_SECRET},
                )
                gateway_status = "abdm_sandbox_authenticated" if resp.status_code == 200 else f"gateway_http_{resp.status_code}"
        except Exception as e:
            gateway_status = f"gateway_unreachable_mock_fallback: {e}"

    return {
        "success":            True,
        "record_id":          record_id,
        "abha_number":        formatted_abha,
        "phone":              phone,
        "consent_artifact":   f"ABDM-CONSENT-{uuid.uuid4().hex[:10].upper()}",
        "mode":               "sandbox_live" if gateway_status == "abdm_sandbox_authenticated" else "mock_abdm_sandbox",
        "gateway_status":     gateway_status,
        "linked_at":          now,
    }


def serialize_to_fhir_r4(record: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a LungLens patient triage/diagnostic record into a valid HL7 FHIR R4 Bundle."""
    rec_id = record.get("record_id", str(uuid.uuid4()))
    created = record.get("created_at")
    if isinstance(created, datetime):
        created_iso = created.isoformat() + "Z"
    else:
        created_iso = str(created or datetime.utcnow().isoformat())

    patient_res_id = f"patient-{record.get('user_id', rec_id)}"
    comp_id = f"comp-{rec_id}"
    diag_id = f"diag-{rec_id}"

    identifiers = [
        {"system": "https://lunglens.in/records", "value": rec_id}
    ]
    if record.get("abha_number"):
        identifiers.append({
            "system": "https://healthid.abdm.gov.in",
            "value": record["abha_number"],
        })

    patient_resource = {
        "resourceType": "Patient",
        "id": patient_res_id,
        "identifier": identifiers,
        "name": [{"text": record.get("patient_name") or "Anonymous Screening Patient"}],
        "communication": [
            {"language": {"text": record.get("language") or "English"}, "preferred": True}
        ],
    }

    entries: List[Dict[str, Any]] = []
    obs_refs: List[Dict[str, str]] = []

    # Primary TB Risk Score Observation
    risk_obs_id = f"obs-tbrisk-{rec_id}"
    risk_score = record.get("tb_risk_score")
    risk_obs = {
        "resourceType": "Observation",
        "id": risk_obs_id,
        "status": "final",
        "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "survey", "display": "Survey"}]}],
        "code": {
            "coding": [{"system": "https://lunglens.in/fhir/CodeSystem/triage", "code": "TB-RISK-SCORE", "display": "AI Pulmonary TB Triage Risk Score"}],
            "text": "TB Triage Risk Probability & Priority",
        },
        "subject": {"reference": f"Patient/{patient_res_id}"},
        "effectiveDateTime": created_iso,
        "valueQuantity": {
            "value": float(risk_score) if risk_score is not None else 0.0,
            "unit": "%",
            "system": "http://unitsofmeasure.org",
            "code": "%",
        },
        "interpretation": [{
            "text": f"Priority {record.get('priority', 'P4')} ({str(record.get('tb_risk_level') or 'pending').upper()})"
        }],
    }
    obs_refs.append({"reference": f"Observation/{risk_obs_id}"})

    # Structured symptom findings as Observations
    symptoms = record.get("normalized_symptoms") or record.get("symptom_answers") or {}
    sym_entries = []
    for k, v in symptoms.items():
        if v in (True, "yes", 1) or (k == "cough_weeks" and isinstance(v, (int, float)) and v > 0):
            obs_id = f"obs-{k}-{rec_id}"[:60]
            sym_obs = {
                "resourceType": "Observation",
                "id": obs_id,
                "status": "final",
                "code": {"text": f"Symptom: {k}"},
                "subject": {"reference": f"Patient/{patient_res_id}"},
                "valueString": f"{v} weeks" if k == "cough_weeks" else "Present",
            }
            sym_entries.append({"fullUrl": f"urn:uuid:{obs_id}", "resource": sym_obs})
            obs_refs.append({"reference": f"Observation/{obs_id}"})

    diagnostic_report: Dict[str, Any] = {
        "resourceType": "DiagnosticReport",
        "id": diag_id,
        "status": "final" if record.get("status") in ("prediction_complete", "l2_complete") else "preliminary",
        "code": {
            "coding": [{"system": "http://loinc.org", "code": "11488-4", "display": "Consult note"}],
            "text": "LungLens L1/L2 Pulmonary TB Screening Report",
        },
        "subject": {"reference": f"Patient/{patient_res_id}"},
        "issued": created_iso,
        "result": obs_refs,
        "conclusion": "; ".join(record.get("tb_explanation") or []) or "AI screening completed.",
    }
    if record.get("l2_pdf_name"):
        diagnostic_report["presentedForm"] = [{
            "contentType": "application/pdf",
            "title": record.get("l2_pdf_name"),
        }]

    composition = {
        "resourceType": "Composition",
        "id": comp_id,
        "status": "final",
        "type": {"coding": [{"system": "http://loinc.org", "code": "34133-9", "display": "Summary of episode note"}]},
        "title": "LungLens Clinical TB Triage & Diagnostic Summary",
        "date": created_iso,
        "subject": {"reference": f"Patient/{patient_res_id}"},
        "author": [{"display": "LungLens Clinical Decision Support"}],
        "section": [{
            "title": "Screening & Diagnostic Findings",
            "entry": [{"reference": f"DiagnosticReport/{diag_id}"}] + obs_refs,
        }],
    }

    entries.extend([
        {"fullUrl": f"urn:uuid:{comp_id}", "resource": composition},
        {"fullUrl": f"urn:uuid:{patient_res_id}", "resource": patient_resource},
        {"fullUrl": f"urn:uuid:{risk_obs_id}", "resource": risk_obs},
        {"fullUrl": f"urn:uuid:{diag_id}", "resource": diagnostic_report},
    ])
    entries.extend(sym_entries)

    return {
        "resourceType": "Bundle",
        "id": f"lunglens-fhir-{rec_id}",
        "meta": {"lastUpdated": datetime.utcnow().isoformat() + "Z"},
        "identifier": {"system": "https://lunglens.in/bundles", "value": rec_id},
        "type": "document",
        "timestamp": created_iso,
        "entry": entries,
    }
