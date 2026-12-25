"""NeuroGrip 的本地患者档案。只保存结构化数据，不调用大模型。"""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4
from typing import Literal
from pydantic import BaseModel, ConfigDict, model_validator

from decision.adjustment_models import GameGoal, GameResult, PatientFeedback, PlanAdjustment
from decision.plan_adjuster import adjust_plan
from schemas import PatientData
from ._privacy import pack, unpack
from . import identity, recall


def default_path() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "NeuroGrip" / "patients.sqlite3"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _key(*ids):
    # 游戏组的外部编号不直接存入索引。
    return hashlib.sha256(json.dumps(ids).encode()).hexdigest()


def _read_adjustment(blob, context) -> PlanAdjustment:
    """兼容旧版评分记录，仅在解密后转换，不改写原数据库。"""
    data = unpack(blob, context)
    data.pop("requires_review", None)
    if data.get("action") == "need_review":
        data["action"] = "check_data"
    return PlanAdjustment.model_validate(data)


def _require_consent(consent):
    if consent is not True:
        raise PermissionError("尚未获得本地保存许可。")


class CheckIn(BaseModel):
    """仅记录已发生的日常活动，不要求患者执行特定动作。"""
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, revalidate_instances="always")
    outcome: Literal["independent", "assisted", "incomplete", "not_attempted"] | None
    new_or_worse_discomfort: bool

    @model_validator(mode="after")
    def require_outcome_or_pause(self):
        if self.outcome is None and not self.new_or_worse_discomfort:
            raise ValueError("没有反馈内容。")
        return self


class PatientStore:
    """本机单用户存储。患者编号只用于查找，不代表身份认证。"""

    def __init__(self, path=None):
        self.path = Path(path) if path is not None else default_path()

    @contextmanager
    def _db(self, *, write=False, create=False):
        if create:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        mode = "rwc" if create else ("rw" if write else "ro")
        uri = self.path.resolve().as_uri() + "?mode=" + mode
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                app_id = db.execute("PRAGMA application_id").fetchone()[0]
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if create and (app_id, version) == (0, 0) and not db.execute(
                    "SELECT 1 FROM sqlite_master LIMIT 1"
                ).fetchone():
                    sql = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
                    for statement in sql.split(";"):
                        if statement.strip():
                            db.execute(statement)
                elif (app_id, version) != (1313296468, 1):
                    raise ValueError("患者库文件或版本不匹配，拒绝读写。")
                yield db

    def initialize(self):
        with self._db(write=True, create=True):
            pass

    def create(self, patient: PatientData, *, consent: bool, initial_draft: dict | None = None) -> str:
        """经一次明确同意，把初次档案和可选的同版草稿放在同一个事务中。"""
        return self._create(patient, consent, initial_draft, False)[0]

    def remember(self, patient, *, consent: bool, initial_draft=None):
        """新建并同时生成本机快捷码，失败则回滚整个事务。"""
        return self._create(patient, consent, initial_draft, True)

    def available_name(self, raw):
        name = identity.nickname(raw)
        if self.path.exists():
            with self._db() as db:
                identity.check_name(db, name)
        return name

    def register(self, patient, name, pin, *, consent: bool, initial_draft=None):
        return self._create(patient, consent, initial_draft, False, account=(name, pin))[0]

    def bind_existing(self, code, name, pin, *, consent: bool):
        _require_consent(consent)
        if not self.path.exists():
            raise KeyError("本机尚无档案")
        with self._db(write=True) as db:
            ref = recall.resolve(db, code)
            identity.bind(db, ref, name, pin)
            return ref

    def login(self, username, pin):
        if not self.path.exists():
            raise identity.IdentityError(identity.DENIED)
        with self._db(write=True) as db:
            result = identity.verify(db, username, pin)
        if result is None:
            raise identity.IdentityError(identity.DENIED)
        return result

    def resolve(self, code):
        """仅支持尚未绑定昵称的旧档案。已绑定者必须通过 login。"""
        if not self.path.exists():
            raise KeyError("本机尚无档案")
        with self._db() as db:
            ref = recall.resolve(db, code)
            if identity.linked(db, ref):
                raise identity.IdentityError("已绑定昵称，请用 PIN 登录。")
            return ref

    def replace_code(self, ref, *, consent: bool):
        _require_consent(consent)
        with self._db(write=True) as db:
            if not db.execute("SELECT 1 FROM patients WHERE patient_ref=?", (ref,)).fetchone():
                raise KeyError("档案不存在")
            return recall.assign(db, ref)

    def _create(self, patient, consent, initial_draft, link, account=None):
        _require_consent(consent)
        ref = uuid4().hex
        now = _now()
        profile = PatientData.model_validate(patient.model_dump()).model_dump()
        blob = pack(profile, f"{ref}/assessment/1")
        if initial_draft is not None:
            if (not isinstance(initial_draft, dict) or initial_draft.get("patient_summary") != profile
                    or initial_draft.get("can_dispatch") is not False):
                raise ValueError("草稿与本次档案不匹配。")
            pid = uuid4().hex
            draft_blob = pack(initial_draft, f"{ref}/draft/{pid}/1")
        with self._db(write=True, create=True) as db:
            db.execute("INSERT INTO patients VALUES (?,?)", (ref, now))
            db.execute("INSERT INTO assessments VALUES (?,?,?,?)", (ref, 1, now, blob))
            if initial_draft is not None:
                db.execute("INSERT INTO plans VALUES (?,?,?,?,?)", (pid, ref, 1, now, draft_blob))
            if account:
                identity.bind(db, ref, *account)
            code = recall.assign(db, ref) if link else None
        return ref, code

    def update(self, ref, patient: PatientData, *, expected_revision: int, consent: bool) -> int:
        """整份资料经确认后追加新版本。并发编辑不能覆盖旧资料。"""
        _require_consent(consent)
        profile = PatientData.model_validate(patient.model_dump()).model_dump()
        with self._db(write=True) as db:
            latest = db.execute("SELECT max(revision) FROM assessments WHERE patient_ref=?",
                                (ref,)).fetchone()[0]
            if latest is None:
                raise KeyError("未找到档案。")
            if latest != expected_revision:
                raise ValueError("资料已更新，请重新读取。")
            version = latest + 1
            blob = pack(profile, f"{ref}/assessment/{version}")
            db.execute("INSERT INTO assessments VALUES (?,?,?,?)", (ref, version, _now(), blob))
            return version

    def load(self, ref, revision=None) -> tuple[int, PatientData]:
        with self._db() as db:
            row = db.execute("""
                SELECT revision,profile FROM assessments
                WHERE patient_ref=? AND (? IS NULL OR revision=?)
                ORDER BY revision DESC LIMIT 1
            """, (ref, revision, revision)).fetchone()
            if row is None:
                raise KeyError("未找到档案或指定版本。")
            version = row["revision"]
            profile = unpack(row["profile"], f"{ref}/assessment/{version}")
            return version, PatientData.model_validate(profile)

    def save_draft(self, ref, revision: int, draft: dict) -> str:
        """为后续方案生成器预留。草稿没有训练授权效力。"""
        if not isinstance(draft, dict) or not draft:
            raise ValueError("请提供非空的方案草稿。")
        plan_id = uuid4().hex
        blob = pack(draft, f"{ref}/draft/{plan_id}/{revision}")
        with self._db(write=True) as db:
            db.execute("INSERT INTO plans VALUES (?,?,?,?,?)",
                       (plan_id, ref, revision, _now(), blob))
        return plan_id

    def record_round(self, ref, plan_id, goal, result, feedback=None, *,
                     candidate_presets=()) -> PlanAdjustment:
        """归档已有游戏结果，允许补交自评。重试不会重复计数，不启动游戏。"""
        g = GameGoal.model_validate(goal)
        r = GameResult.model_validate(result)
        f = PatientFeedback.model_validate(feedback) if feedback is not None else None
        if (g.session_id, g.task_id, g.game_id, g.metric) != (
            r.session_id, r.task_id, r.game_id, r.metric
        ) or (f and (f.session_id, f.task_id, f.game_id, f.result_id) != (
            r.session_id, r.task_id, r.game_id, r.result_id
        )):
            raise ValueError("任务、成绩与反馈不属于同一局。")
        key = _key(r.result_id)
        ctx = f"{ref}/{plan_id}/{key}"
        game = {"goal": g.model_dump(), "result": r.model_dump()}
        now = _now()
        with self._db(write=True) as db:
            if not db.execute("SELECT 1 FROM plans WHERE patient_ref=? AND plan_id=?",
                              (ref, plan_id)).fetchone():
                raise KeyError("未找到该患者的方案。")
            old = db.execute("SELECT * FROM training_sessions WHERE result_key=?", (key,)).fetchone()
            if old is None:
                db.execute("INSERT INTO training_sessions VALUES (?,?,?,?,?)",
                           (key, _key(g.session_id, g.task_id), plan_id, now, pack(game, ctx)))
                version = 0
            else:
                if old["plan_id"] != plan_id or unpack(old["game_data"], ctx) != game:
                    raise ValueError("结果编号冲突，已拒绝覆写。")
                saved = db.execute("SELECT * FROM adjustments WHERE result_key=? "
                                   "ORDER BY version DESC LIMIT 1", (key,)).fetchone()
                version = saved["version"]
                last = _read_adjustment(saved["candidate"], f"{ctx}/decision/{version}")
                if f is None:
                    return last
                if version:
                    previous = db.execute("SELECT self_report FROM patient_feedback "
                                          "WHERE result_key=? AND version=?", (key,version)).fetchone()
                    if unpack(previous[0], f"{ctx}/feedback/{version}") == f.model_dump():
                        return last
                    if last.action != "ask_feedback" and not (
                        f.wants_to_stop or f.new_or_worse_discomfort
                    ):
                        raise ValueError("该局已有最终反馈，不能自动覆盖。")
            decision = adjust_plan(g, r, f, candidate_presets=candidate_presets)
            if f is not None:
                version += 1
                db.execute("INSERT INTO patient_feedback VALUES (?,?,?,?)",
                           (key, version, now, pack(f.model_dump(), f"{ctx}/feedback/{version}")))
            db.execute("INSERT INTO adjustments VALUES (?,?,?,?)",
                       (key,version,now,pack(decision.model_dump(), f"{ctx}/decision/{version}")))
            return decision

    def history(self, ref) -> list[dict]:
        """按时间返回方案和各次训练，保留补交反馈之前的判断。"""
        with self._db() as db:
            if not db.execute("SELECT 1 FROM patients WHERE patient_ref=?", (ref,)).fetchone():
                raise KeyError("未找到档案。")
            plans = []
            for plan in db.execute("SELECT * FROM plans WHERE patient_ref=? ORDER BY created_at",
                                   (ref,)):
                pid, revision = plan["plan_id"], plan["revision"]
                entry = dict(plan)
                entry["draft"] = unpack(plan["draft"], f"{ref}/draft/{pid}/{revision}")
                entry["rounds"] = []
                for row in db.execute("SELECT * FROM training_sessions WHERE plan_id=? "
                                      "ORDER BY recorded_at", (pid,)):
                    key = row["result_key"]
                    ctx = f"{ref}/{pid}/{key}"
                    game = unpack(row["game_data"], ctx)
                    game["recorded_at"] = row["recorded_at"]
                    game["reviews"] = []
                    for review in db.execute("""
                        SELECT a.*, f.self_report FROM adjustments a LEFT JOIN patient_feedback f
                        USING(result_key,version) WHERE a.result_key=? ORDER BY a.version
                    """, (key,)):
                        version = review["version"]
                        game["reviews"].append({
                            "recorded_at": review["recorded_at"],
                            "feedback": unpack(review["self_report"], f"{ctx}/feedback/{version}")
                                        if review["self_report"] else None,
                            "adjustment": _read_adjustment(
                                review["candidate"], f"{ctx}/decision/{version}"
                            ).model_dump(),
                        })
                    entry["rounds"].append(game)
                plans.append(entry)
            return plans

    def record_check_in(self, ref, revision, entry: CheckIn, *, consent: bool):
        _require_consent(consent)
        entry = CheckIn.model_validate(entry)
        key = uuid4().hex
        blob = pack(entry.model_dump(), f"{ref}/check-in/{revision}/{key}")
        with self._db(write=True) as db:
            current = db.execute("SELECT max(revision) FROM assessments WHERE patient_ref=?",
                                 (ref,)).fetchone()[0]
            if current is None or current != revision:
                raise ValueError("请重新读取当前档案。")
            # 仅首次确认记录时扩展旧库，纯查询不写库。
            db.execute("""CREATE TABLE IF NOT EXISTS daily_check_ins (
                id TEXT PRIMARY KEY NOT NULL, patient_ref TEXT NOT NULL,
                revision INTEGER NOT NULL, recorded_at TEXT NOT NULL, payload BLOB NOT NULL,
                FOREIGN KEY(patient_ref, revision) REFERENCES assessments ON DELETE CASCADE
            ) STRICT""")
            db.execute("INSERT INTO daily_check_ins VALUES (?,?,?,?,?)",
                       (key, ref, revision, _now(), blob))

    def check_ins(self, ref, revision=None):
        with self._db() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_check_ins'").fetchone():
                return []
            rows = db.execute("""SELECT * FROM daily_check_ins WHERE patient_ref=?
                                 AND (? IS NULL OR revision=?) ORDER BY recorded_at, rowid""",
                              (ref, revision, revision))
            result = []
            for row in rows:
                data = unpack(row["payload"], f"{ref}/check-in/{row['revision']}/{row['id']}")
                entry = CheckIn.model_validate(data)
                result.append(dict(revision=row["revision"], recorded_at=row["recorded_at"], **entry.model_dump()))
            return result

    def has_pending_pause(self, ref) -> bool:
        """既往暂停不因更新资料或新开局而自动解除。"""
        return self.pause_in_history(self.check_ins(ref), self.history(ref))

    @staticmethod
    def pause_in_history(entries, history):
        return any(item["new_or_worse_discomfort"] for item in entries) or any(
            review["adjustment"]["action"] == "pause"
            for plan in history
            for game in plan["rounds"]
            for review in game["reviews"]
        )

    def delete(self, ref, *, confirmed=False):
        if confirmed is not True:
            raise PermissionError("未确认删除。")
        with self._db(write=True) as db:
            if not db.execute("DELETE FROM patients WHERE patient_ref=?", (ref,)).rowcount:
                raise KeyError("未找到档案。")
