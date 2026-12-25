"""按已提供的诊断检索研究笔记。无需模型、患者存储或网络。"""

from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata

from langchain_core.documents import Document

from schemas import PatientData
from .knowledge_base import DATABASE, search
from .intent import analyze_intent


# 只接受清晰的病名和别名。绝不从症状、治疗目标或医嘱猜测诊断。
ALIASES = {
    "脑卒中": ("卒中", "中风", "脑梗死", "脑梗塞", "脑梗", "缺血性脑卒中", "脑卒中后遗症",
              "stroke", "ischemic stroke", "post-stroke"),
    "帕金森病": ("帕金森", "parkinson's disease", "parkinson disease", "PD"),
    "类风湿关节炎": ("类风湿性关节炎", "rheumatoid arthritis", "RA"),
    "手骨关节炎": ("手部骨关节炎", "手部骨性关节炎", "hand osteoarthritis", "hand OA"),
    "腕管综合征": ("腕管综合症", "carpal tunnel syndrome", "CTS"),
    "桡骨远端骨折": ("distal radius fracture", "distal radial fracture"),
    "手指屈肌腱术后": ("手指屈肌腱修复术后", "屈指肌腱修复术后", "flexor tendon repair"),
    "糖尿病性手部神经病变": ("糖尿病手部神经病变", "diabetic hand neuropathy"),
    "周围神经损伤": ("上肢周围神经损伤", "外周神经损伤", "peripheral nerve injury"),
    "脑性瘫痪": ("脑瘫", "cerebral palsy"),
    "脊髓损伤": ("spinal cord injury", "SCI"),
}

# 每组是检索词，不表示同一训练可以改善组内的所有功能。
TOPICS = {
    "握力": ("握力", "抓握力量", "握不紧", "握不住", "grip strength", "grip force"),
    "抓握": ("拿杯", "端杯", "拿东西", "抓握", "握持", "握稳", "拿稳", "握住", "grasp", "grip", "hold", "holding"),
    "松手": ("松手", "松开", "抓放", "放下", "release", "let go", "letting go"),
    "捏持": ("捏力", "捏握", "捏持", "对指", "pinch"),
    "精细动作": ("精细", "灵巧", "灵活", "筷子", "扣纽扣", "写字", "dexterity", "fine motor"),
    "日常活动": ("日常", "生活自理", "吃饭", "穿衣", "daily living", "daily activities", "daily life"),
    "居家": ("居家", "在家", "家庭训练", "home"),
    "麻木": ("手麻", "麻木", "发麻", "numbness", "tingling"),
    "疼痛": ("疼", "疼痛", "痛", "pain"),
    "僵硬": ("僵硬", "僵直", "stiffness"),
    "节奏": ("节奏", "音乐", "节拍", "rhythm", "musicglove", "music", "pacing"),
    "视觉反馈": ("视觉反馈", "屏幕反馈", "visual feedback", "visual force feedback"),
    "生物反馈": ("生物反馈", "biofeedback"),
}


def _norm(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().replace("’", "'").split())


def _condition(text: str) -> str | None:
    """整段匹配，避免把“排除腕管综合征”或多病种文字误当成确诊。"""
    value = _norm(text).strip("。.")
    value = re.sub(r"^(?:诊断为|确诊为|诊断[: ]*)\s*", "", value)
    value = re.sub(r"^(?:左|右|双)(?:侧|手|腕)?\s*", "", value)
    value = re.sub(r"\s*\((?:左|右|双)(?:侧|手|腕)?\)$", "", value)
    for name, aliases in ALIASES.items():
        if value in {_norm(a) for a in (name, *aliases)}:
            return name
    return None


def _topics(text: str) -> set[str]:
    text = _norm(text)
    return {
        label for label, terms in TOPICS.items()
        if any((re.search(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])", text)
                if t.isascii() else t in text) for t in terms)
    }


@dataclass
class Retrieval:
    status: str
    message: str
    documents: list[Document]


def retrieve_evidence(patient: PatientData, *, top_k: int = 3,
                      db_path: Path = DATABASE) -> Retrieval:
    """供决策层调用。按诊断限定候选，康复目标优先于症状，结果仅供文献复核。"""
    if type(top_k) is not int or top_k < 1:
        raise ValueError("top_k 必须是正整数")
    if not (patient.diagnosis or "").strip():
        return Retrieval("missing_diagnosis", "缺少诊断信息，未按症状推断疾病。", [])
    condition = _condition(patient.diagnosis)
    if not condition:
        return Retrieval("unmatched_diagnosis", "病名未匹配或表述不明确，需核对原报告。", [])

    rows = search(condition=condition, db_path=db_path)
    goals = _topics(patient.rehabilitation_goal or "")
    linked = analyze_intent(patient).linked_topics - goals
    symptoms = _topics(" ".join(patient.symptoms)) - goals - linked
    ranked = []
    for row in rows:
        if row["status"] != "research_only" or not row["references"]:
            continue
        # 主题相关性仅用于排序，不按治疗效果大小或游戏分数排名。
        focus = _topics(" ".join(row[k] or "" for k in ("topic_zh", "aim")))
        # 人群描述中提及的困难并不等于论文评估了这个训练目标。
        covered = focus | _topics(" ".join(row[k] or "" for k in ("method", "outcomes")))
        hit_goals = sorted((goals | linked) & covered)
        hit_symptoms = sorted(symptoms & (covered | _topics(row["population"] or "")))
        priority = (-len((goals | linked) & focus), -len(hit_goals), -len(hit_symptoms), row["record_id"])

        reasons = [f"同病种：{condition}"]
        if goals & covered:
            reasons.append("目标相关主题：" + "、".join(sorted(goals & covered)))
        if linked & covered:
            reasons.append("症状与医嘱共同支持的动作：" + "、".join(sorted(linked & covered)))
        if hit_symptoms:
            reasons.append("症状相关主题：" + "、".join(hit_symptoms))
        if not (hit_goals or hit_symptoms):
            reasons.append("仅匹配病种")
        fields = (("研究人群", "population"), ("研究设计", "design"), ("研究目标", "aim"),
                  ("方法", "method"), ("对照", "comparison"), ("评价指标", "outcomes"),
                  ("研究结果", "findings"), ("局限", "limitations"), ("核对备注", "review_note"))
        excerpt = "\n".join(f"{label}：{row[key]}" for label,key in fields if row[key])
        metadata = {key: row[key] for key in (
            "record_id", "condition_zh", "topic_zh", "owner", "filename", "sheet", "source_row",
            "reading_status", "references", "status",
        )}
        metadata["match_reasons"] = reasons
        metadata["game_id"] = row["game_id"]
        metadata["goal_topics"] = hit_goals
        metadata["source"] = row["references"][0]["url"]
        doc = Document(id=row["record_id"], page_content=excerpt, metadata=metadata)
        ranked.append((priority, doc))

    if not ranked:
        return Retrieval("no_evidence", "当前研究库没有该病种可供检索的记录。", [])
    ranked.sort(key=lambda pair: pair[0])
    return Retrieval("research_only", "以下为同病种的研究摘录，仅供核对。人群和适用性仍需复核。",
                     [doc for _,doc in ranked[:top_k]])
