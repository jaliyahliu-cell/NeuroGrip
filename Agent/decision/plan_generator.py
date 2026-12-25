"""综合康复草稿。模型只能在本地允许的备选项中选择，不能开具训练剂量。"""
from __future__ import annotations

import re
import sqlite3
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from output.patient_brief import patient_brief
from schemas import PatientData
from .adjustment_models import Game
from .knowledge_base import DATABASE
from .intent import analyze_intent
from .model_choice import select_choice
from .plan_text import COPY
from .progress import reflection, summarize
from .retriever import retrieve_evidence
from .safety_checker import check_safety

Language = Literal["zh", "en", "ru"]
Focus = Literal["hold", "release", "fine", "daily"]


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class Choice(Record):
    focus: Focus
    activity: Literal["fine_task", "timeline", "environment"]


class Progress(Record):
    records: int
    last_outcome: Literal["independent", "assisted", "incomplete", "not_attempted"] | None
    reminder: str
    attempts: int = 0
    recent_independent: int = 0
    previous_independent: int | None = None
    pattern: str = "insufficient"
    game_rounds: int = 0
    last_game_difficulty: str | None = None


class Plan(Record):
    language: Language
    patient_summary: PatientData
    patient_brief: str = ""  # 旧版存档没有此字段
    long_term_goal: str
    stage_goal: str
    session_goal: str
    daily_living: str
    work_habits: str
    non_game_activity: str
    rest_and_activity: str
    progress: Progress
    precautions: str
    recommended_game: Game | None
    game_status: Literal["candidate_only", "no_match"]
    game_notice: str
    game_goal: str | None
    duration: None = None
    frequency: None = None
    difficulty: None = None
    game_parameters: None = None
    can_dispatch: Literal[False] = False

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.recommended_game is None) != (self.game_status == "no_match"):
            raise ValueError("游戏候选状态不一致。")
        if (self.game_goal is None) != (self.recommended_game is None):
            raise ValueError("候选游戏及其观察目标必须同时存在。")
        if self.long_term_goal != self.patient_summary.rehabilitation_goal:
            raise ValueError("长期目标需保留患者原意。")
        return self


class PlanResult(Record):
    status: Literal["blocked", "insufficient_evidence", "unavailable", "draft"]
    code: str
    message: str
    plan: Plan | None = None
    mode: Literal["rules", "ai", "fallback"] = "rules"
    fallback_reason: str | None = None
    can_dispatch: Literal[False] = False

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.status == "draft") != (self.plan is not None):
            raise ValueError("只有草稿状态可携带方案。")
        return self


def _language(goal: str) -> Language:
    if re.search(r"[\u4e00-\u9fff]", goal):
        return "zh"
    if re.search("[а-яё]", goal, re.I):
        return "ru"
    return "en" if re.search("[a-z]", goal, re.I) else "zh"


def _choose(intent, docs, llm, outcome, practice_summary=None):
    # 同一目标有多个动作时，优先采用症状和医嘱共同指向的动作。
    focus = next((key for key in intent.options if key in intent.reported and key in intent.advised),
                 intent.options[0])
    activity = "fine_task" if focus == "fine" else "timeline"
    if outcome in ("assisted", "incomplete"):
        activity = "environment"
    default = Choice(focus=focus, activity=activity)
    if llm is None:
        return default, "rules", None
    choice, reason = select_choice(llm, intent, docs, outcome, Choice, practice_summary)
    if choice is None:
        return default, "fallback", reason
    return choice, "ai", None


def _candidate(focus, docs, goal):
    # 团队的 game_id 只标记研究方向。须同时匹配目标、游戏、具体动作主题。
    if re.search(r"禁止|避免|不要|不想|不能|不愿|\b(?:not|avoid|no)\b|не хочу", goal, re.I):
        return None
    mapping = {"hold": ("balloon_flight", {"抓握", "握力"}),
               "release": ("rhythm_training", {"松手"})}
    if focus not in mapping:
        return None
    game, topics = mapping[focus]
    if any(d.metadata["game_id"] == game and topics.intersection(d.metadata["goal_topics"])
           for d in docs):
        return game
    return None


def generate_plan(patient: PatientData, *, prior_pause=False, llm=None, db_path=DATABASE,
                  language: Language | None = None, check_ins=(), rounds=(), practice_summary=None) -> PlanResult:
    """新会话入口。读取已保存患者时使用 generate_for_profile，以包含跨版本暂停信号。"""
    patient = PatientData.model_validate(patient.model_dump())
    if any(item["new_or_worse_discomfort"] for item in check_ins):
        prior_pause = True
    safety = check_safety(patient, prior_pause=prior_pause)
    if not safety.can_generate_draft:
        if safety.codes[0] == "history_pause" and any(x["new_or_worse_discomfort"] for x in check_ins):
            index = ("zh", "en", "ru").index(language or _language(patient.rehabilitation_goal or ""))
            return PlanResult(status="blocked", code="history_pause", message=(
                "您记录了新的不适或不适加重。请暂停训练并联系医生。本次不安排游戏。",
                "You reported new or worsening discomfort. Pause training and contact your clinician. No game is scheduled.",
                "Вы сообщили о новом или усилившемся дискомфорте. Приостановите занятия и свяжитесь с врачом. Игра не назначена."
            )[index])
        return PlanResult(status="blocked", code=safety.codes[0], message=safety.reasons[0])
    goal = patient.rehabilitation_goal
    lang = language or _language(goal)
    index = ("zh", "en", "ru").index(lang)

    def text(key):
        return COPY[key][index]

    try:
        evidence = retrieve_evidence(patient, db_path=db_path, top_k=30)
    except (sqlite3.Error, OSError):
        return PlanResult(status="unavailable", code="db_error", message=text("db_error"))
    if evidence.status != "research_only" or not evidence.documents:
        return PlanResult(status="insufficient_evidence", code=evidence.status, message=text("no_evidence"))
    docs = evidence.documents
    condition = docs[0].metadata["condition_zh"]
    work = {"腕管综合征": "cts", "手骨关节炎": "arthritis",
            "类风湿关节炎": "arthritis"}.get(condition, "work")
    last_outcome = check_ins[-1]["outcome"] if check_ins else None
    intent = analyze_intent(patient)
    choice, mode, reason = _choose(intent, docs, llm, last_outcome, practice_summary)
    candidate = _candidate(choice.focus, docs, goal)
    history = summarize(check_ins, rounds, lang)
    prompt = None if last_outcome == "not_attempted" else reflection(history, lang)
    activity = prompt or text("record" if last_outcome == "not_attempted" else choice.activity)
    plan = Plan(
        language=lang, patient_summary=patient, long_term_goal=goal,
        patient_brief=patient_brief(language=lang, goal=goal, outcome=last_outcome,
                                    activity=choice.activity, game=candidate,
                                    task=intent.task, focus=choice.focus,
                                    history_note=history.note, reflection=prompt),
        stage_goal=text(choice.focus), session_goal=text("session"),
        daily_living=text("adaptive" if work == "arthritis" and choice.focus == "fine" else "home"),
        work_habits=text(work),
        non_game_activity=activity, rest_and_activity=text("rest"),
        progress=Progress(records=len(check_ins),
                          last_outcome=last_outcome, attempts=history.attempts,
                          recent_independent=history.recent_independent,
                          previous_independent=history.previous_independent,
                          pattern=history.pattern, game_rounds=history.game_rounds,
                          last_game_difficulty=history.last_game_difficulty,
                          reminder=text("compare" if check_ins else "record")),
        precautions=text("stop"), recommended_game=candidate,
        game_status="candidate_only" if candidate else "no_match",
        game_notice=text("candidate" if candidate else "no_game"),
        game_goal=text(candidate) if candidate else None,
    )
    return PlanResult(status="draft", code="draft_only", message=plan.game_notice, plan=plan, mode=mode,
                      fallback_reason=reason)


def generate_for_profile(store, ref: str, *, llm=None, language=None, db_path=DATABASE):
    """用当前档案生成。数据库读取出错直接中断，绝不按无历史降级。"""
    revision, patient = store.load(ref)
    history = store.history(ref)
    entries = store.check_ins(ref)
    rounds = [game for plan in history if plan["revision"] == revision for game in plan["rounds"]]
    current_entries = [x for x in entries if x["revision"] == revision]
    result = generate_plan(patient, prior_pause=store.pause_in_history(entries, history), rounds=rounds,
                           check_ins=current_entries, llm=llm, language=language, db_path=db_path)
    if result.plan and (store.load(ref)[0] != revision or store.check_ins(ref) != entries
                        or store.history(ref) != history):
        return revision, PlanResult(status="blocked", code="profile_changed",
                                    message="资料或暂停状态已变化，请重新读取。")
    return revision, result
