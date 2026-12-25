"""把生活任务与已报告的动作线索分开。只生成观察方向，不推断诊断或训练许可。"""
from dataclasses import dataclass
import re
import unicodedata

from schemas import PatientData


@dataclass(frozen=True)
class Intent:
    task: str
    options: tuple[str, ...]
    reported: tuple[str, ...]
    advised: tuple[str, ...]
    contextual: bool = False

    @property
    def linked_topics(self):
        if not self.contextual:
            return set()
        return {"抓握" if focus == "hold" else "松手" for focus in self.options}


_FINE = re.compile(r"精细|筷子|餐具|扣子|纽扣|写字|捏持|chopsticks|buttons?|writing|pinch|пуговиц|писать")
_RELEASE = re.compile(r"松手|松开|抓放|放下|释放|release|let go|отпуск")
_HOLD = re.compile(r"握持|握力|抓握|持握|拿稳|握稳|握住|拿杯|端杯|握不稳|拿不稳|\b(?:grasp|hold|holding|grip)\b|удерж")
_DRINK = re.compile(r"喝水|喝完水|饮水|喝茶|喝咖啡|水杯|杯子|\b(?:drink\w*|cup|glass)\b|пить|чашк")
_CARRY = re.compile(r"提袋|拿东西|拿取物品|拿手机|端碗|提购物袋|carry a bag|pick up an object")
_SLIP = re.compile(
    r"(?:不自觉|不自主|无意|意外|不由自主|非自主|容易|提前|突然).{0,7}(?:松手|松开|脱手|释放)|"
    r"脱手|滑落|掉落|拿不住|握不住|(?:拿|握|抓|端|持).{0,8}不(?:太|够)?稳|"
    r"不稳.{0,4}(?:握|抓|拿)|(?:involuntary|unintentional|accidental|premature).{0,10}(?:release|let go)|"
    r"\b(?:dropping|slipping|unstable grip|drops?)\b")
_RELEASE_ISSUE = re.compile(r"难以松|无法松|松不开|松手困难|松开困难|松手慢|release difficulty|difficulty (?:letting go|releasing)")
_NEGATED = re.compile(r"^(?:没有|否认|无明显|未出现|没有出现|不存在)|无(?:抓握|握持|松手)困难|(?:握持|抓握|松手)(?:正常|无异常)|\b(?:no|denies|without)\b")


def _norm(value):
    return unicodedata.normalize("NFKC", value or "").strip().casefold()


def _signals(values, *, advice=False):
    tags = set()
    for raw in values:
        for phrase in re.split(r"[，,、。；;！!\n]", _norm(raw)):
            if not phrase or _NEGATED.search(phrase) or re.search(r"禁止|避免|无需|不需要|不要|不建议", phrase):
                continue
            slip = _SLIP.search(phrase)
            if slip or _HOLD.search(phrase) or re.search(r"手部稳定|持物|拿东西|稳稳拿", phrase):
                tags.add("hold")
            # 意外松脱与按要求主动松手是两个不同的问题。
            if _RELEASE_ISSUE.search(phrase) or (not slip and _RELEASE.search(phrase) and
                    (advice or "主动松" in phrase)):
                tags.add("release")
    return tuple(sorted(tags))


def analyze_intent(patient: PatientData) -> Intent:
    goal = _norm(patient.rehabilitation_goal)
    task = "drink" if _DRINK.search(goal) else "carry" if _CARRY.search(goal) else "other"
    reported = _signals(patient.symptoms)
    advised = _signals([patient.doctor_advice], advice=True)
    explicit = []
    if _FINE.search(goal):
        explicit.append("fine")
    if _RELEASE.search(goal) and not _SLIP.search(goal):
        explicit.append("release")
    if _HOLD.search(goal) or _SLIP.search(goal):
        explicit.append("hold")
    if explicit:
        return Intent(task, tuple(explicit), reported, advised)
    if task != "other" and not re.search(r"吞咽|呛咳|呛水|吸管|swallow|chok|straw", goal):
        # 仅靠“喝水”不能指定手部动作，要求症状和医嘱分别支持同一方向。
        shared = tuple(k for k in reported if k in advised)
        if shared:
            return Intent(task, shared, reported, advised, contextual=True)
    return Intent(task, ("daily",), reported, advised)
