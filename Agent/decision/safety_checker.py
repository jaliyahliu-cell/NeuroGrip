"""NeuroGrip 本地审查。文本只用于拦截，绝不用于授权。规则依据见 SAFETY.md。"""
import re
import unicodedata

from schemas import PatientData, SafetyResult, SafetyStatus as Status


class SafetyStop(Exception):
    def __init__(self, result: SafetyResult):
        self.result = result
        super().__init__(result.reasons[0])


def _result(status, code, reason, *, missing=()):
    return SafetyResult(status=status, codes=(code,), reasons=(reason,),
                        missing_fields=missing)


def _norm(value):
    text = unicodedata.normalize("NFKC", value or "").casefold()
    return re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text).strip()


_UNKNOWN = {"", "-", "?", "未知", "不详", "不确定", "不清楚", "不记得", "不知道", "未提供",
            "未填写", "待补充", "跳过", "未说明", "暂无", "无", "无医嘱", "暂无医嘱", "没有",
            "未给出", "未提及", "未告知", "未明确", "none", "null", "n/a", "unknown"}
_HAND = {"左", "右", "双", "左手", "右手", "双手", "左侧", "右侧", "两手", "双侧",
         "左手和右手", "双手均有", "left", "right", "both", "left hand", "right hand", "both hands"}
_NAMES = {"age":"年龄", "diagnosis":"诊断", "affected_hand":"患手", "symptoms":"症状或无症状说明",
          "disease_duration":"病程", "doctor_advice":"医嘱及训练限制", "rehabilitation_goal":"康复目标"}


def _missing(patient):
    missing = []
    for name, value in patient.model_dump().items():
        if name == "age":
            unknown = value is None or value <= 0
        elif name == "symptoms":
            unknown = not any(_norm(s) not in _UNKNOWN for s in value)
        else:
            unknown = _norm(value) in _UNKNOWN
        if unknown:
            missing.append(name)
    return tuple(missing)


# 有限的危险提示词，不是排除诊断的工具。顺序优先于缺失字段和历史记录。
_NEURO = re.compile(
    r"口角歪斜|嘴角歪|口齿不清|言语不清|说话(?:含糊|不清|困难)|无法说话|说不出话|"
    r"(?:左|右|单侧|一侧|半边|半身|手臂|胳膊|上肢|肢体|手脚|手).{0,10}"
    r"(?:麻木|无力|没力|没有力气|使不上劲|抬不起|抬不动|发麻|瘫软|动不了|麻了)|"
    r"手麻|手臂麻|胳膊麻|"
    r"slurred speech|facial droop|(?:arm|hand|one side).{0,12}(?:weak|numb)|"
    r"(?:weakness|numbness).{0,18}(?:arm|hand|one side)"
)
_SUDDEN = re.compile(r"突然|突发|忽然|刚刚|刚才|猛然|一下子|sudden|just now")
_URGENT = re.compile(
    r"剧烈(?:的)?(?:手|腕|疼|痛)|剧痛|疼痛剧烈|疼得受不了|(?:手|腕|指).{0,5}严重疼痛|"
    r"(?:手|腕|指).{0,10}(?:变形|发紫|变紫|变蓝|发蓝|失去知觉|失去感觉|完全没感觉|感觉丧失|无法活动)|"
    r"(?:失去|丧失).{0,6}(?:手|腕|指).{0,4}(?:感觉|知觉)|"
    r"severe (?:wrist |hand )?pain|lost (?:all )?feeling in (?:my |the )?hand"
)
_RESTRICTION = re.compile(
    r"(?:严禁|禁止|禁忌|不能|不可|不宜|不允许|不要|避免|不得|暂缓|暂停|停止|不建议|禁做|勿|暂不|切勿|禁|不可以)"
    r".{0,10}(?:用力|握|抓|捏|负重|抗阻|训练|运动|活动|锻炼|练习|康复)|"
    r"(?:先别|别|不准|不适合|暂不做|暂停|不做|禁止|不能|不得).{0,8}(?:练|玩游戏|使劲|提重物|承重|发力)|"
    r"(?:不负重|禁止活动|避免提重物|静养|固定休息|禁止使用患手)|"
    r"\b(?:do not|don't|no|avoid|stop|must not|cannot) (?:any |forceful |heavy |hand |resisted )?"
    r"(?:lifting|training|grip|squeez|exercise|practice|use of|repetitive|movement)|"
    r"仅(?:限|可|允许)?.{0,4}被动|只能.{0,3}被动|制动|禁止承重|禁负重|禁握|"
    r"暂时不(?:能|可|建议|允许).{0,5}(?:练|用力|握|负重)|"
    r"(?:no|avoid|stop|do not|must not|not cleared for) (?:any )?"
    r"(?:grip|squeez|load|exercis|training|weight.bearing|resistance)|passive (?:motion|movement) only"
)
_WORSE = re.compile(
    r"(?:疼痛|手痛|手疼|麻木|不适|肿胀|肿痛|无力)(?:(?!没有|未|不|无|没).){0,6}(?:加重|恶化|越来越重|明显增加)|"
    r"(?:越来越|比之前更|比昨天更)(?:痛|疼|麻|肿)|"
    r"(?:新出现|新发|加重的).{0,6}(?:疼|痛|肿|麻|无力|不适)|"
    r"(?:worse|worsening|increased|new) (?:pain|swelling|numbness)"
)


def screen_text(text: str) -> SafetyResult | None:
    """处理一次输入。未命中仅表示没有匹配到这些模式。"""
    text = _norm(text)
    # 仅消除明确否定的短语，避免一处否定掩盖后面的其他症状。
    text = re.sub(r"(?:否认|未出现|没有出现|没有|并无|无)(?:突然|突发)?(?:出现)?"
                  r"(?:剧烈疼痛|剧痛|口角歪斜|言语不清|说话不清|新出现的不适|疼痛加重|麻木加重|"
                  r"(?:左|右|一侧)?(?:手臂|手|上肢)(?:无力|麻木))", " ", text)
    text = re.sub(r"\b(?:denies|no) (?:sudden )?(?:severe (?:hand |wrist )?pain|"
                  r"slurred speech|facial droop|arm weakness|arm numbness)\b", " ", text)
    if (_SUDDEN.search(text) and _NEURO.search(text)) or re.search(
        r"口角歪斜|嘴角歪|说话不清|言语不清|口齿不清|slurred speech|facial droop", text
    ):
        return _result(Status.EMERGENCY, "sudden_neurological_signs",
                       "如果正在或刚刚出现突发无力、麻木、口角歪斜或说话不清，立即停止训练并联系当地急救服务（中国大陆拨 120），不要等待系统回复。")
    if _URGENT.search(text):
        return _result(Status.URGENT, "urgent_hand_symptoms",
                       "若目前有手腕剧痛、明显变色变形或感觉丧失，请停止训练，尽快到急诊评估。")
    if re.search(r"我想停|我不想(?:继续|练)|不想训练|停止本次训练|暂停本次训练|i want to stop", text):
        return _result(Status.PAUSE, "patient_stop", "已按你的意愿停止本次流程。")
    if _RESTRICTION.search(text):
        return _result(Status.PAUSE, "possible_restriction",
                       "记录中可能存在活动限制。已暂停，请核对原始医嘱中的活动限制。")
    if _WORSE.search(text):
        return _result(Status.PAUSE, "symptom_change",
                       "记录中提到新增或加重的不适。请暂停训练并联系负责康复的专业人员。")
    return None


def _profile_text(patient):
    return "；".join(v for v in (patient.diagnosis, patient.affected_hand, *patient.symptoms,
                            patient.disease_duration, patient.doctor_advice, patient.rehabilitation_goal) if v)


def guard_intake(value: str | PatientData) -> None:
    """在外部请求和追问前调用。一旦命中，结束当前自动流程。"""
    result = screen_text(_profile_text(value) if isinstance(value, PatientData) else value)
    if result:
        raise SafetyStop(result)


def check_safety(patient: PatientData, *, prior_pause: bool | None = False) -> SafetyResult:
    """未关联档案时仅检查本次资料。已关联档案须传入历史检查结果，未知时传 None。"""
    patient = PatientData.model_validate(patient.model_dump())
    alert = screen_text(_profile_text(patient))
    if alert:
        return alert
    if prior_pause is True:
        return _result(Status.PAUSE, "history_pause", "历史记录有尚未解除的暂停或不适信号，本次不生成草稿。")
    if prior_pause is not False:
        return _result(Status.PAUSE, "history_unknown", "暂时无法确认档案中的暂停状态，请稍后重试。")
    missing = _missing(patient)
    if missing:
        return _result(Status.NEED_INFO, "incomplete_profile",
                       "仍然缺失或需核对：" + "、".join(_NAMES[f] for f in missing) + "。", missing=missing)
    if _norm(patient.affected_hand) not in _HAND:
        return _result(Status.NEED_INFO, "unclear_hand", "请确认患手是左手、右手还是双手。",
                       missing=("affected_hand",))
    diagnosis = _norm(patient.diagnosis)
    if re.search(r"疑似|可能|待查|待定|排除|待确诊|未确诊|尚未|不明确|[?]|possible|suspected|rule out", diagnosis):
        return _result(Status.NEED_INFO, "uncertain_diagnosis", "诊断表述尚不明确，请核对医院报告。",
                       missing=("diagnosis",))
    if re.search(r"术后|手术|骨折|肌腱修复|post.?op|fracture|tendon repair|surgery", _norm(_profile_text(patient))):
        return _result(Status.PAUSE, "recovery_stage",
                       "需核对恢复阶段、允许的动作和负荷范围。当前流程不自动处理此类情况。")
    return _result(Status.READY_FOR_DRAFT, "draft_only",
                   "当前资料可用于起草方案。草稿不能直接启动训练。")
