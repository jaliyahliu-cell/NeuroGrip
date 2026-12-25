"""Local NG1 text adapter. No persistent patient storage or game commands."""
import asyncio
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
import re
import json
from threading import Lock
from time import monotonic
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from decision.plan_generator import generate_plan
from decision.safety_checker import guard_intake, check_safety, SafetyStop
from patient_input.patient_checker import FIELD_QUESTIONS
from patient_store import recall
from schemas import PatientData

TTL = 15 * 60
MAX_SESSIONS = 64
lock = Lock()


@dataclass
class Thread:
    touched: float
    patient: PatientData | None = None
    question: str = ""
    pending: PatientData | None = None
    stopped: str = ""


threads: dict[str, Thread] = {}


def expire():
    now = monotonic()
    for key in list(threads):
        if now - threads[key].touched >= TTL:
            del threads[key]


async def cleanup():
    while True:
        await asyncio.sleep(30)
        if lock.acquire(blocking=False):
            try:
                expire()
            finally:
                lock.release()


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(cleanup())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        threads.clear()


app = FastAPI(title="NeuroGrip local text assistant", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    if "origin" in request.headers:
        return JSONResponse({"error": "server requests only"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"error": "Invalid text request"}, status_code=422)


class PriorTurn(BaseModel):
    user: str = Field(max_length=1500)
    assistant: str = Field(max_length=1500)


class Message(BaseModel):
    history: list[PriorTurn] = Field(default_factory=list,max_length=20)
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    session_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    language: Literal["en-US", "en", "zh-CN", "zh"]
    channel: Literal["text"]
    patient_text: str = Field(min_length=1, max_length=1500)
    processing_consent: bool
    external_consent: bool = False
    practice_summary: str | None = Field(default=None, max_length=500)


class DemoTargets(BaseModel):
    """Round counts for the interface only, never a device prescription."""
    balloon_flight: int = Field(default=2, gt=0)
    rhythm_training: int = Field(default=4, gt=0)


class Reply(BaseModel):
    demo_targets: DemoTargets | None = None
    paused: bool = False
    summary_text: str
    follow_up_question: str = ""


@app.get("/health")
def health():
    return {"status": "ok", "attachments": False, "history_days": 7}


FIELDS = dict(age="age", diagnosis="confirmed diagnosis", affected_hand="affected hand (left, right or both)",
              symptoms="symptoms", disease_duration="duration", doctor_advice="clinician's advice and limits",
              rehabilitation_goal="daily activity goal")
STOPS = {
    "sudden_neurological_signs": "Stop training. For sudden weakness, numbness, facial droop or trouble speaking, call local emergency services immediately. Do not wait for chat.",
    "urgent_hand_symptoms": "Stop training and seek urgent medical assessment for these symptoms.",
    "patient_stop": "This session has been stopped at your request.",
    "possible_restriction": "Training paused. Check the activity restrictions with your clinician.",
    "symptom_change": "Pause training and contact your clinician about new or worsening symptoms.",
    "recovery_stage": "Review the recovery stage and limits with your clinician before training.",
}


def stop_text(result, zh):
    return result.reasons[0] if zh else STOPS.get(result.codes[0], "Paused. Please check with your clinician.")


def extract(state, text):
    from patient_input.patient_parser import parse_patient, extract_new_info
    from config import llm
    model = llm.bind(timeout=24)
    if state.patient is None:
        return parse_patient(text, model=model)
    return extract_new_info(state.patient, state.question or "用户补充或更正资料", text, model=model)


def make_summary(patient, lang, practice_summary=None):
    from config import llm
    return generate_plan(patient, llm=llm.bind(timeout=24), language=lang, practice_summary=practice_summary)


def respond(state, msg, zh):
    text = msg.patient_text
    if state.stopped:
        return Reply(summary_text=state.stopped, paused=True)
    guard_intake(text)
    def private(value):
        return recall.contains_code(value) or re.search(r"(?<!\d)\d{6}(?!\d)|记忆码|档案号|\bpin\b",value,re.I)
    if private(text):
        return Reply(summary_text="请移除 PIN 或档案编号。" if zh else "Remove any PIN or record number.")
    if text.lower().rstrip("?") == "how is the time in target calculated":
        return Reply(summary_text="Time in target is the percentage of recorded hold samples inside the target range. It is not a diagnosis.")
    if not msg.external_consent:
        return Reply(summary_text="请先确认允许使用 DeepSeek。尚未发送。" if zh else
                     "DeepSeek consent is required. Nothing was sent to the model.")
    if state.pending:
        answer = text.casefold()
        if answer in ("yes", "y", "是", "确认"):
            state.patient = state.pending
        elif answer not in ("no", "n", "否", "取消"):
            return Reply(summary_text=state.question)
        state.pending = None
        state.question = ""
    elif state.patient and text.casefold() in ("skip", "跳过", "不知道", "不清楚"):
        return Reply(summary_text="已跳过。资料不足，暂不生成草稿。" if zh else
                     "Skipped. There is not enough information to produce a draft.")
    else:
        if msg.history:
            # Keep the current reply separate for confirmation and safety checks.
            prior=[turn.model_dump() for turn in msg.history if not private(turn.user) and not private(turn.assistant)]
            text=json.dumps({"previous_dialog":prior,"current_message":text},ensure_ascii=False)
        update = extract(state, text)
        guard_intake(update)
        if state.patient is None:
            state.patient = update
        else:
            old = state.patient.model_dump()
            merged = old.copy()
            missing = check_safety(state.patient).missing_fields
            changes = []
            for key, value in update.model_dump().items():
                if value in (None, "", []):
                    continue
                if key == "symptoms":
                    merged[key] = list(dict.fromkeys(old[key] + value))
                    continue
                if old[key] != value and key not in missing:
                    changes.append(f"{key if zh else FIELDS[key]} ({old[key]} → {value})")
                merged[key] = value
            revised = PatientData.model_validate(merged)
            guard_intake(revised)
            if changes:
                state.pending = revised
                state.question = "是否接受以上更新？请回答是或否。" if zh else "Apply these changes? Reply yes or no."
                return Reply(summary_text="\n".join(changes), follow_up_question=state.question)
            state.patient = revised
    result = check_safety(state.patient)
    if result.missing_fields:
        state.question = (" ".join(FIELD_QUESTIONS[k] for k in result.missing_fields) if zh else
                          "Please provide your " + ", ".join(FIELDS[k] for k in result.missing_fields) + ".")
        return Reply(summary_text="还需要补充信息，可以回复“跳过”。" if zh else
                     "More information is needed. You may reply 'skip'.", follow_up_question=state.question)
    if not result.can_generate_draft:
        raise SafetyStop(result)
    state.question = ""
    plan = make_summary(state.patient, "zh" if zh else "en", msg.practice_summary)
    if plan.status != "draft" or plan.plan is None:
        return Reply(summary_text=plan.message)
    targets = DemoTargets()
    brief = plan.plan.patient_brief
    line = (f"演示任务（非医疗处方）：热气球 {targets.balloon_flight} 局，节奏大师 {targets.rhythm_training} 局。"
            if zh else f"Demo only, not a prescription. Balloon Flight × {targets.balloon_flight} · Rhythm Training × {targets.rhythm_training}.")
    from output.patient_brief import with_demo_targets
    return Reply(summary_text=with_demo_targets(brief, plan.plan.language, plan.plan.recommended_game, line),
                 demo_targets=targets)


@app.post("/chat")
def chat(msg: Message) -> Reply:
    zh = msg.language.startswith("zh")
    if not msg.processing_consent:
        return Reply(summary_text="未授权，未处理。" if zh else "Processing was not authorized.")
    if not lock.acquire(blocking=False):
        return Reply(summary_text="正在处理其他请求，请稍后重试。" if zh else "Busy. Please retry shortly.")
    try:
        expire()
        key = msg.session_id
        if key not in threads and len(threads) >= MAX_SESSIONS:
            return Reply(summary_text="会话已满。" if zh else "Session limit reached.")
        state = threads.setdefault(key, Thread(monotonic()))
        state.touched = monotonic()
        try:
            return respond(state, msg, zh)
        except SafetyStop as exc:
            state.stopped = stop_text(exc.result, zh)
            state.patient = state.pending = None
            state.question = ""
            return Reply(summary_text=state.stopped, paused=True)
        except Exception:
            # Never echo provider errors, prompts, secrets or medical data.
            return Reply(summary_text="处理失败，未生成小结。请检查模型配置或稍后重试。" if zh else
                         "No summary generated. Check model configuration or try again later.")
    finally:
        lock.release()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8017, access_log=False, proxy_headers=False)
