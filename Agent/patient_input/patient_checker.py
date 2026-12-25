from schemas import PatientData


def check_missing_fields(patient: PatientData) -> list[str]:

    missing_fields = []

    patient_dict = patient.model_dump()

    for field, value in patient_dict.items():

        if value is None or value == "" or value == []:
            missing_fields.append(field)

    return missing_fields

FIELD_QUESTIONS = {
    "age": "请问您今年多少岁？",
    "diagnosis": "医院给出的诊断结果是什么？",
    "affected_hand": "您的左手、右手还是双手存在问题？",
    "symptoms": "您目前有哪些不适症状？",
    "disease_duration": "这些症状已经持续多久了？",
    "doctor_advice": "医生是否给出了康复建议或运动限制？",
    "rehabilitation_goal": "您希望通过康复训练恢复哪些日常能力？"
}


def generate_questions(missing_fields: list[str]) -> list[str]:

    questions = []

    for field in missing_fields:
        if field in FIELD_QUESTIONS:
            questions.append(FIELD_QUESTIONS[field])

    return questions