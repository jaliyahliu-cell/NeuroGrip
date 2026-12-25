from schemas import PatientData
from patient_store import recall
from decision.safety_checker import check_safety, guard_intake
from .patient_checker import FIELD_QUESTIONS
from .patient_parser import extract_new_info
from .patient_state import merge_patient_data
from pydantic import ValidationError


def complete_patient_info(patient: PatientData) -> PatientData:

    """合并缺项为一次自然语言追问。患者可跳过，缺失内容交由安全检查处理。"""
    guard_intake(patient)
    result = check_safety(patient)
    fields = result.missing_fields
    if not fields:
        return patient

    question = " ".join(FIELD_QUESTIONS[field] for field in fields)
    if len(fields) > 1:
        question = "可以用一句话补充这些信息。" + question
    answer = input(f"\nAgent：{question}（不清楚可跳过）\n患者：").strip()
    if answer in ("", "结束", "不知道", "跳过", "不清楚"):
        return patient

    guard_intake(answer)
    if recall.contains_code(answer) or (len(answer.strip()) >= 10 and recall.looks_local(answer)):
        print("请勿在补充病历时输入记忆码。未发送这段回答。")
        return patient
    try:
        new_info = extract_new_info(patient, question, answer)
    except ValidationError:
        print("未能识别补充信息，已保留原来的资料。")
        return patient

    guard_intake(new_info)
    # 不把“未知”等待补字段误判为新旧信息冲突。已有事实的更改仍需患者核对。
    replacements = {name: getattr(new_info, name) for name in fields
                    if name != "symptoms" and getattr(new_info, name) not in (None, "")}
    return merge_patient_data(patient.model_copy(update=replacements), new_info)
