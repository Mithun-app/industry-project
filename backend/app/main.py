from __future__ import annotations

import hmac
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

from .assistant import answer_question, diagnose_image, load_chunks  # noqa: E402
from .call_assistant import (  # noqa: E402
    build_twilio_reply_twiml,
    build_twilio_welcome_twiml,
    finalize_call_session,
    process_voice_turn,
    trigger_outbound_twilio_call,
)
from .config import DEFAULT_PLANTS, get_auth_config, get_integration_status  # noqa: E402
from .email_service import send_email_async  # noqa: E402
from .operations import (  # noqa: E402
    MAX_UPLOAD_BYTES,
    create_call_session,
    create_work_order,
    dashboard_summary,
    delete_upload,
    find_similar_incidents,
    get_work_order,
    initialize_store,
    list_call_sessions,
    list_documents,
    list_email_outbox,
    list_safety_signoffs,
    list_work_orders,
    record_feedback,
    record_query,
    record_safety_signoff,
    save_upload,
    update_work_order_status,
)
from .pdf_export import render_work_order_pdf  # noqa: E402

app = FastAPI(title="Forge — Industrial Knowledge Assistant", version="1.0.0")


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    plant: Optional[str] = Field(default=None, max_length=120)
    machine: Optional[str] = Field(default=None, max_length=120)
    doc_type: Optional[str] = Field(default=None, max_length=40)
    operator: str = Field(default="Operator", max_length=120)


class FeedbackRequest(BaseModel):
    query_id: int = Field(gt=0)
    vote: str


class DiagnosisRequest(BaseModel):
    symptom: str = Field(min_length=2, max_length=500)
    plant: Optional[str] = Field(default=None, max_length=120)


class WorkOrderRequest(BaseModel):
    asset: str = Field(min_length=1, max_length=120)
    issue: str = Field(min_length=2, max_length=1000)
    observations: str = Field(default="", max_length=1500)
    requested_by: str = Field(default="Operator", max_length=120)
    plant: str = Field(default="Chennai Utilities", max_length=120)
    priority: str = Field(default="medium", max_length=20)
    email_notify: bool = Field(default=False)


class WorkOrderStatusRequest(BaseModel):
    status: str = Field(min_length=2, max_length=30)


class SafetySignoffRequest(BaseModel):
    asset: str = Field(min_length=1, max_length=120)
    plant: str = Field(default="Chennai Utilities", max_length=120)
    operator_name: str = Field(min_length=1, max_length=120)
    loto_verified: bool = True
    zero_energy_verified: bool = True
    ppe_verified: bool = True
    notes: str = Field(default="", max_length=800)


class DataEmailRequest(BaseModel):
    category: str = Field(default="data_request", max_length=60)
    subject: str = Field(min_length=2, max_length=200)
    details: str = Field(min_length=2, max_length=4000)
    asset: str = Field(default="", max_length=120)
    plant: str = Field(default="Chennai Utilities", max_length=120)
    requested_by: str = Field(default="Operator", max_length=120)


class AuthVerifyRequest(BaseModel):
    role: str = Field(min_length=2, max_length=30)
    pin: str = Field(default="", max_length=64)


class CallStartRequest(BaseModel):
    caller: str = Field(default="Operator", max_length=120)
    plant: str = Field(default="Chennai Utilities", max_length=120)


class CallTurnRequest(BaseModel):
    session_id: str = Field(min_length=3, max_length=64)
    utterance: str = Field(min_length=2, max_length=1000)
    plant: str = Field(default="Chennai Utilities", max_length=120)
    caller: str = Field(default="Operator", max_length=120)


class CallEndRequest(BaseModel):
    email_summary: bool = True


class OutboundCallRequest(BaseModel):
    to_number: str = Field(min_length=6, max_length=30)
    plant: str = Field(default="Chennai Utilities", max_length=120)


def _check_role_access(role: str | None, pin: str | None, allowed_roles: set[str]) -> str:
    clean_role = (role or "operator").strip().lower()
    if clean_role not in allowed_roles:
        raise HTTPException(status_code=403, detail=f"Role '{clean_role}' cannot perform this action.")
    auth_cfg = get_auth_config()
    if clean_role == "admin" and auth_cfg.admin_pin:
        if not hmac.compare_digest(pin or "", auth_cfg.admin_pin):
            raise HTTPException(status_code=401, detail="Valid Admin PIN is required.")
    elif clean_role == "lead" and auth_cfg.lead_pin:
        valid_lead = hmac.compare_digest(pin or "", auth_cfg.lead_pin)
        valid_admin = bool(auth_cfg.admin_pin) and hmac.compare_digest(pin or "", auth_cfg.admin_pin)
        if not (valid_lead or valid_admin):
            raise HTTPException(status_code=401, detail="Valid Maintenance Lead PIN is required.")
    return clean_role


@app.on_event("startup")
def startup() -> None:
    initialize_store()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/config/status")
def config_status() -> dict[str, Any]:
    return {"plants": list(DEFAULT_PLANTS), **get_integration_status()}


@app.post("/api/auth/verify")
def verify_role(request: AuthVerifyRequest) -> dict[str, Any]:
    role = request.role.strip().lower()
    if role not in {"operator", "lead", "admin"}:
        raise HTTPException(status_code=422, detail="Role must be operator, lead, or admin.")
    _check_role_access(role, request.pin, {"operator", "lead", "admin"})
    return {"verified": True, "role": role}


@app.get("/api/documents")
def documents(plant: Optional[str] = None) -> dict[str, Any]:
    return {"documents": list_documents(plant=plant)}


@app.delete("/api/documents/{upload_id}")
def remove_document(
    upload_id: str,
    x_forge_role: Optional[str] = Header(default="operator"),
    x_forge_pin: Optional[str] = Header(default=""),
) -> dict[str, str]:
    _check_role_access(x_forge_role, x_forge_pin, {"lead", "admin"})
    if not delete_upload(upload_id):
        raise HTTPException(status_code=404, detail="Uploaded document not found.")
    load_chunks.cache_clear()
    return {"status": "deleted"}


@app.post("/api/upload")
async def upload_document(
    file: UploadFile = File(...),
    plant: str = Form(default="Chennai Utilities", max_length=120),
    machine: str = Form(default="", max_length=120),
    document_type: str = Form(default="", max_length=40),
    requested_by: str = Form(default="Operator", max_length=120),
    mail_to_admin: bool = Form(default=True),
) -> dict[str, Any]:
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 25 MB limit.")
    filename = file.filename or "upload"
    content_type = file.content_type
    try:
        result = save_upload(
            filename,
            content,
            plant=plant,
            machine=machine or None,
            document_type=document_type or None,
            uploaded_by=requested_by,
        )
        load_chunks.cache_clear()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()

    email_result: dict[str, Any] | None = None
    if mail_to_admin:
        email_result = await send_email_async(
            category="data_upload",
            subject=f"[Forge Data Upload] {result['source']} ({result['plant']})",
            body=(
                f"A new document/data file was submitted in Forge.\n\n"
                f"File: {result['source']}\n"
                f"Plant: {result['plant']}\n"
                f"Machine: {result.get('machine') or 'Not specified'}\n"
                f"Type: {result.get('document_type') or 'Auto'}\n"
                f"Indexed chunks: {result['chunk_count']}\n"
                f"Submitted by: {requested_by}\n"
            ),
            attachment_name=result["source"],
            attachment_bytes=content,
            attachment_mime=content_type,
        )
    result["email_result"] = email_result
    return result


@app.post("/api/requests/email")
async def email_data_request(request: DataEmailRequest) -> dict[str, Any]:
    body = (
        f"Category: {request.category}\n"
        f"Plant: {request.plant}\n"
        f"Asset: {request.asset or 'Not specified'}\n"
        f"Requested by: {request.requested_by}\n"
        f"Submitted (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n\n"
        f"Details:\n{request.details}\n"
    )
    return await send_email_async(
        category=request.category,
        subject=f"[Forge Request] {request.subject}",
        body=body,
    )


@app.post("/api/chat")
async def chat(request: ChatRequest) -> dict[str, Any]:
    question = request.question.strip()
    result = await answer_question(
        question,
        plant=request.plant,
        machine=request.machine,
        doc_type=request.doc_type,
    )
    result["query_id"] = record_query(
        question,
        result["answer_mode"],
        result["has_evidence"],
        plant=request.plant or "Chennai Utilities",
        role=request.operator,
    )
    return result


@app.post("/api/feedback")
def feedback(request: FeedbackRequest) -> dict[str, str]:
    try:
        record_feedback(request.query_id, request.vote)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "recorded"}


@app.post("/api/diagnose")
def diagnose(request: DiagnosisRequest) -> dict[str, Any]:
    result = find_similar_incidents(request.symptom, plant=request.plant)
    result["query_id"] = record_query(
        request.symptom,
        "incident_retrieval",
        bool(result["matches"]),
        plant=request.plant or "Chennai Utilities",
    )
    return result


@app.post("/api/diagnose-image")
async def image_diagnosis(
    image: UploadFile = File(...),
    question: str = Form(default="", max_length=500),
    asset: str = Form(default="", max_length=120),
    plant: str = Form(default="Chennai Utilities", max_length=120),
    requested_by: str = Form(default="Operator", max_length=120),
    mail_to_admin: bool = Form(default=True),
) -> dict[str, Any]:
    allowed = {"image/jpeg", "image/png", "image/webp"}
    if image.content_type not in allowed:
        raise HTTPException(status_code=415, detail="Use a JPEG, PNG, or WebP photo.")
    content = await image.read(10 * 1024 * 1024 + 1)
    await image.close()
    if not content or len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Photo must be between 1 byte and 10 MB.")

    ai_status = "analyzed"
    try:
        diagnosis = await diagnose_image(content, image.content_type, question)
    except RuntimeError as exc:
        ai_status = "vision_unconfigured"
        diagnosis = {
            "likely_issue": "Visual inspection logged for engineering review (local vision model not configured).",
            "observations": f"Photo '{image.filename or 'capture.jpg'}' ({len(content)} bytes) received with operator note: {question or 'None provided'}.",
            "safe_next_steps": "If there is immediate danger, stop the asset safely, follow approved site LOTO procedures, and await qualified maintenance review.",
            "safety_warning": f"Automated image AI unavailable ({exc}). Do not touch energized, pressurized, hot, moving, or chemical equipment.",
        }

    email_result: dict[str, Any] | None = None
    if mail_to_admin:
        filename = Path(image.filename or "machine-photo.jpg").name
        email_result = await send_email_async(
            category="photo_request",
            subject=f"[Forge Photo Request] {asset or 'Equipment Photo'} — {plant}",
            body=(
                f"An equipment photo diagnosis request was submitted in Forge.\n\n"
                f"Plant: {plant}\n"
                f"Asset: {asset or 'Not specified'}\n"
                f"Submitted by: {requested_by}\n"
                f"Operator description: {question or 'None provided'}\n"
                f"Vision AI status: {ai_status}\n\n"
                f"Possible issue: {diagnosis['likely_issue']}\n"
                f"Observations: {diagnosis['observations']}\n"
                f"Safe next steps: {diagnosis['safe_next_steps']}\n"
                f"Safety warning: {diagnosis['safety_warning']}\n"
            ),
            attachment_name=filename,
            attachment_bytes=content,
            attachment_mime=image.content_type,
        )

    return {**diagnosis, "ai_status": ai_status, "email_result": email_result}


@app.get("/api/work-orders")
def get_work_orders(plant: Optional[str] = None) -> dict[str, Any]:
    return {"work_orders": list_work_orders(plant=plant)}


@app.post("/api/work-orders")
async def add_work_order(request: WorkOrderRequest) -> dict[str, Any]:
    try:
        order = create_work_order(
            asset=request.asset,
            issue=request.issue,
            observations=request.observations,
            requested_by=request.requested_by,
            plant=request.plant,
            priority=request.priority,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    email_result: dict[str, Any] | None = None
    if request.email_notify:
        pdf_bytes = render_work_order_pdf(_work_order_pdf_fields(order))
        email_result = await send_email_async(
            category="work_order",
            subject=f"[Forge Work Order #{order['id']}] {order['asset']} ({order['priority'].upper()})",
            body=(
                f"Work Order #{order['id']} created in Forge.\n"
                f"Asset: {order['asset']}\nPlant: {order['plant']}\nPriority: {order['priority']}\n"
                f"Issue: {order['issue']}\nObservations: {order['observations'] or 'None'}\n"
                f"Requested by: {order['requested_by']}\n"
            ),
            attachment_name=f"forge-work-order-{order['id']}.pdf",
            attachment_bytes=pdf_bytes,
            attachment_mime="application/pdf",
        )
    return {"work_order": order, "email_result": email_result}


@app.patch("/api/work-orders/{order_id}")
def patch_work_order(
    order_id: int,
    request: WorkOrderStatusRequest,
    x_forge_role: Optional[str] = Header(default="operator"),
    x_forge_pin: Optional[str] = Header(default=""),
) -> dict[str, Any]:
    _check_role_access(x_forge_role, x_forge_pin, {"operator", "lead", "admin"})
    try:
        order = update_work_order_status(order_id, request.status)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"work_order": order}


@app.post("/api/work-orders/{order_id}/email")
async def email_work_order(order_id: int) -> dict[str, Any]:
    order = get_work_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Work order not found.")
    pdf_bytes = render_work_order_pdf(_work_order_pdf_fields(order))
    return await send_email_async(
        category="work_order",
        subject=f"[Forge Work Order #{order['id']}] {order['asset']} ({order['priority'].upper()})",
        body=(
            f"Work Order #{order['id']} dispatched from Forge.\n"
            f"Asset: {order['asset']}\nPlant: {order['plant']}\nPriority: {order['priority']}\n"
            f"Status: {order['status']}\nIssue: {order['issue']}\n"
        ),
        attachment_name=f"forge-work-order-{order['id']}.pdf",
        attachment_bytes=pdf_bytes,
        attachment_mime="application/pdf",
    )


def _work_order_pdf_fields(order: dict[str, Any]) -> list[tuple[str, str]]:
    return [
        ("Work Order ID", f"WO-{order['id']}"),
        ("Plant", str(order.get("plant") or "Chennai Utilities")),
        ("Asset", str(order["asset"])),
        ("Priority", str(order.get("priority") or "medium").upper()),
        ("Status", str(order.get("status") or "open").upper()),
        ("Reported issue", str(order["issue"])),
        ("Observations", str(order.get("observations") or "Not provided")),
        ("Requested by", str(order.get("requested_by") or "Operator")),
        ("Created (UTC)", str(order.get("created_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))),
        ("Required review", "Qualified maintenance planner and site safety review"),
    ]


@app.post("/api/work-orders.pdf")
def work_order_pdf(request: WorkOrderRequest) -> Response:
    fields = [
        ("Plant", request.plant),
        ("Asset", request.asset),
        ("Priority", request.priority.upper()),
        ("Reported issue", request.issue),
        ("Observations", request.observations or "Not provided"),
        ("Requested by", request.requested_by),
        ("Created (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")),
        ("Required review", "Qualified maintenance planner and site safety review"),
    ]
    pdf_bytes = render_work_order_pdf(fields)
    return Response(
        pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=forge-work-order-draft.pdf"},
    )


@app.get("/api/safety/checklists")
def get_safety_checklists() -> dict[str, Any]:
    return {"signoffs": list_safety_signoffs()}


@app.post("/api/safety/checklists")
def add_safety_checklist(request: SafetySignoffRequest) -> dict[str, Any]:
    if not (request.loto_verified and request.zero_energy_verified and request.ppe_verified):
        raise HTTPException(status_code=422, detail="LOTO, zero-energy verification, and PPE must all be confirmed before sign-off.")
    signoff = record_safety_signoff(
        asset=request.asset,
        plant=request.plant,
        operator_name=request.operator_name,
        loto_verified=request.loto_verified,
        zero_energy_verified=request.zero_energy_verified,
        ppe_verified=request.ppe_verified,
        notes=request.notes,
    )
    return {"signoff": signoff}


@app.get("/api/emails")
def get_emails() -> dict[str, Any]:
    return {"emails": list_email_outbox()}


@app.post("/api/emails/test")
async def send_test_email(
    x_forge_role: Optional[str] = Header(default="operator"),
    x_forge_pin: Optional[str] = Header(default=""),
) -> dict[str, Any]:
    _check_role_access(x_forge_role, x_forge_pin, {"lead", "admin"})
    return await send_email_async(
        category="system_test",
        subject="[Forge] Test Notification",
        body=(
            "This is a test notification from Forge Industrial Knowledge Assistant.\n"
            f"Timestamp (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n"
        ),
    )


@app.post("/api/call/session/start")
def start_call(request: CallStartRequest) -> dict[str, Any]:
    session = create_call_session(channel="browser", caller=request.caller, plant=request.plant)
    return {"session": session}


@app.post("/api/call/turn")
async def call_turn(request: CallTurnRequest) -> dict[str, Any]:
    return await process_voice_turn(
        session_id=request.session_id,
        utterance=request.utterance.strip(),
        plant=request.plant,
        caller=request.caller,
        channel="browser",
    )


@app.post("/api/call/session/{session_id}/end")
async def end_call(session_id: str, request: CallEndRequest) -> dict[str, Any]:
    session = await finalize_call_session(session_id, email_summary=request.email_summary)
    if not session:
        raise HTTPException(status_code=404, detail="Call session not found.")
    return {"session": session}


@app.get("/api/call/sessions")
def get_calls() -> dict[str, Any]:
    return {"sessions": list_call_sessions()}


@app.post("/api/call/outbound")
async def outbound_call(
    request: Request,
    payload: OutboundCallRequest,
    x_forge_role: Optional[str] = Header(default="operator"),
    x_forge_pin: Optional[str] = Header(default=""),
) -> dict[str, Any]:
    _check_role_access(x_forge_role, x_forge_pin, {"lead", "admin"})
    webhook_url = str(request.url_for("twilio_voice"))
    try:
        return await trigger_outbound_twilio_call(to_number=payload.to_number, webhook_url=webhook_url)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Twilio API error: {exc}") from exc


@app.post("/api/call/twilio/voice", name="twilio_voice")
async def twilio_voice(
    request: Request,
    CallSid: str = Form(default="twilio-call"),
    From: str = Form(default="Phone Caller"),
) -> Response:
    create_call_session(session_id=CallSid, channel="twilio", caller=From, plant="Chennai Utilities")
    gather_url = str(request.url_for("twilio_gather"))
    twiml = build_twilio_welcome_twiml(gather_url)
    return Response(twiml, media_type="application/xml")


@app.post("/api/call/twilio/gather", name="twilio_gather")
async def twilio_gather(
    request: Request,
    CallSid: str = Form(default="twilio-call"),
    From: str = Form(default="Phone Caller"),
    SpeechResult: str = Form(default=""),
) -> Response:
    gather_url = str(request.url_for("twilio_gather"))
    utterance = SpeechResult.strip()
    if not utterance:
        twiml = build_twilio_reply_twiml("I did not catch that. Please repeat your equipment or safety question.", gather_url)
        return Response(twiml, media_type="application/xml")
    turn = await process_voice_turn(
        session_id=CallSid,
        utterance=utterance,
        plant="Chennai Utilities",
        caller=From,
        channel="twilio",
    )
    twiml = build_twilio_reply_twiml(turn["spoken_text"], gather_url)
    return Response(twiml, media_type="application/xml")


@app.post("/api/call/twilio/status")
async def twilio_status(
    CallSid: str = Form(default=""),
    CallStatus: str = Form(default=""),
) -> dict[str, str]:
    if CallSid and CallStatus in {"completed", "canceled", "failed", "busy", "no-answer"}:
        await finalize_call_session(CallSid, email_summary=True)
    return {"status": "ok"}


@app.get("/api/admin/summary")
def admin_summary(
    x_forge_role: Optional[str] = Header(default="admin"),
    x_forge_pin: Optional[str] = Header(default=""),
) -> dict[str, Any]:
    _check_role_access(x_forge_role, x_forge_pin, {"lead", "admin"})
    return {**dashboard_summary(), "integration_status": get_integration_status()}


@app.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse(url="/prototype.html")


app.mount("/", StaticFiles(directory=PROJECT_ROOT, html=True), name="project-files")
