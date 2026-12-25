from schemas import PatientData
from decision.safety_checker import guard_intake


def merge_patient_data(
    current: PatientData,
    new: PatientData
) -> PatientData:

    current_data = current.model_dump()
    new_data = new.model_dump()

    for field, value in new_data.items():

        # 忽略空信息
        if value is None or value == "" or value == []:
            continue

        # 合并症状并去重
        if field == "symptoms":
            current_data[field] = list(
                dict.fromkeys(current_data[field] + value)
            )
            continue

        # 补充缺失信息
        if current_data[field] in [None, ""]:
            current_data[field] = value

        # 处理信息冲突
        elif current_data[field] != value:

            print(f"\n检测到信息冲突：{field}")
            print(f"原始信息：{current_data[field]}")
            print(f"新增信息：{value}")

            confirm = input("是否更新为新增信息？(y/n)：")
            guard_intake(confirm)

            if confirm.strip().lower() == "y":
                current_data[field] = value

    return PatientData.model_validate(current_data)
