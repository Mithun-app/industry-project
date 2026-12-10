from pathlib import Path
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import email_service  # noqa: E402
from app.assistant import load_chunks  # noqa: E402
from app.main import app  # noqa: E402


def _setup_temp_data(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGE_DATA_DIR", str(tmp_path / "forge_data"))
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    monkeypatch.delenv("FORGE_ADMIN_PIN", raising=False)
    monkeypatch.delenv("FORGE_LEAD_PIN", raising=False)
    load_chunks.cache_clear()
    return TestClient(app)


def test_upload_data_indexes_and_logs_email_to_recipient(tmp_path, monkeypatch):
    client = _setup_temp_data(tmp_path, monkeypatch)
    res = client.post(
        "/api/upload",
        data={
            "plant": "Chennai Utilities",
            "machine": "C-204",
            "document_type": "sop",
            "requested_by": "Mithun",
            "mail_to_admin": "true",
        },
        files={"file": ("compressor_c204_sop.txt", b"Compressor C-204 Safety SOP: Isolate breaker B-12 before maintenance.", "text/plain")},
    )
    assert res.status_code == 200
    payload = res.json()
    assert payload["source"] == "compressor_c204_sop.txt"
    assert payload["email_result"]["recipient"] == "mithunkkk@gmail.com"
    assert payload["email_result"]["status"] == "queued_smtp_not_configured"

    chat = client.post("/api/chat", json={"question": "How do I isolate Compressor C-204?", "machine": "C-204"})
    assert chat.status_code == 200
    assert any(c["source"] == "compressor_c204_sop.txt" for c in chat.json()["citations"])


def test_photo_request_logs_and_mails_via_smtp_when_configured(tmp_path, monkeypatch):
    client = _setup_temp_data(tmp_path, monkeypatch)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_USER", "forge@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-demo")

    sent_messages = []
    monkeypatch.setattr(email_service, "_deliver_smtp", lambda msg: sent_messages.append(msg))

    res = client.post(
        "/api/diagnose-image",
        data={"question": "Seal weeping on P-101", "asset": "P-101", "plant": "Chennai Utilities", "requested_by": "Mithun"},
        files={"image": ("pump_leak.png", b"\x89PNG\r\n\x1a\nfake-image-bytes", "image/png")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["email_result"]["sent"] is True
    assert body["email_result"]["recipient"] == "mithunkkk@gmail.com"
    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "mithunkkk@gmail.com"
    attachments = list(sent_messages[0].iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_filename() == "pump_leak.png"


def test_call_assistant_voice_turns_and_twilio_twiml(tmp_path, monkeypatch):
    client = _setup_temp_data(tmp_path, monkeypatch)
    start = client.post("/api/call/session/start", json={"caller": "Mithun", "plant": "Chennai Utilities"})
    assert start.status_code == 200
    sid = start.json()["session"]["id"]

    turn = client.post(
        "/api/call/turn",
        json={"session_id": sid, "utterance": "How do I isolate a high voltage motor and escalate to supervisor?", "plant": "Chennai Utilities", "caller": "Mithun"},
    )
    assert turn.status_code == 200
    tdata = turn.json()
    assert tdata["has_evidence"] is True
    assert tdata["safety_warnings"]
    assert tdata["escalated_email"]["recipient"] == "mithunkkk@gmail.com"

    end = client.post(f"/api/call/session/{sid}/end", json={"email_summary": True})
    assert end.status_code == 200
    assert end.json()["session"]["status"] == "ended"

    voice = client.post("/api/call/twilio/voice", data={"CallSid": "CA123", "From": "+919999999999"})
    assert voice.status_code == 200
    assert "<Gather" in voice.text

    gather = client.post("/api/call/twilio/gather", data={"CallSid": "CA123", "From": "+919999999999", "SpeechResult": "Pump P-101 seal torque"})
    assert gather.status_code == 200
    assert "<Response>" in gather.text


def test_work_orders_pdf_safety_signoff_and_role_pins(tmp_path, monkeypatch):
    client = _setup_temp_data(tmp_path, monkeypatch)

    wo = client.post(
        "/api/work-orders",
        json={"asset": "P-101", "issue": "High bearing temperature", "priority": "high", "requested_by": "Mithun", "email_notify": True},
    )
    assert wo.status_code == 200
    order_id = wo.json()["work_order"]["id"]
    assert wo.json()["email_result"]["recipient"] == "mithunkkk@gmail.com"

    patch = client.patch(f"/api/work-orders/{order_id}", json={"status": "in_progress"})
    assert patch.status_code == 200
    assert patch.json()["work_order"]["status"] == "in_progress"

    pdf = client.post("/api/work-orders.pdf", json={"asset": "P-101", "issue": "High bearing temperature"})
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")

    bad_loto = client.post(
        "/api/safety/checklists",
        json={"asset": "P-101", "operator_name": "Mithun", "loto_verified": True, "zero_energy_verified": False, "ppe_verified": True},
    )
    assert bad_loto.status_code == 422

    good_loto = client.post(
        "/api/safety/checklists",
        json={"asset": "P-101", "operator_name": "Mithun", "loto_verified": True, "zero_energy_verified": True, "ppe_verified": True},
    )
    assert good_loto.status_code == 200

    monkeypatch.setenv("FORGE_ADMIN_PIN", "4321")
    denied = client.get("/api/admin/summary", headers={"X-Forge-Role": "admin", "X-Forge-Pin": "0000"})
    assert denied.status_code == 401
    allowed = client.get("/api/admin/summary", headers={"X-Forge-Role": "admin", "X-Forge-Pin": "4321"})
    assert allowed.status_code == 200
    assert allowed.json()["work_orders_total"] == 1
