"""从一局游戏的结果和患者自评生成下一次的候选得分目标。无网络、无写库、无下发。"""

from collections.abc import Sequence
from decimal import Decimal

from .adjustment_models import (
    Action, BalloonParams, GameGoal, GamePreset, GameResult, PatientFeedback,
    PlanAdjustment, TargetProposal,
)


def _valid_score(goal: GameGoal, result: GameResult) -> bool:
    """核对完整局的计分单位和分母，避免部分数据被当作完整训练。"""
    n, d = result.numerator, result.denominator
    if n is None or d is None or d <= 0 or not 0 <= n <= d:
        return False
    if isinstance(goal.params, BalloonParams):
        return result.unit == "s" and d == goal.params.duration_s
    return result.unit == "beats" and d == goal.params.beat_count and n.is_integer()


def _next_preset(
    goal: GameGoal, presets: Sequence[GamePreset | dict], higher: bool
) -> GamePreset | None:
    """只在相同玩法、相同训练参数的候选中选相邻一档。"""
    choices = []
    versions = {(goal.preset_id, goal.preset_version): (goal.target_ratio, goal.params)}
    for item in presets:
        preset = GamePreset.model_validate(item)
        if preset.game_id != goal.game_id:
            continue
        key = (preset.preset_id, preset.preset_version)
        definition = (preset.target_ratio, preset.params)
        if key in versions and versions[key] != definition:
            return None  # 同一版本对应多个定义，不能猜测
        versions[key] = definition
        if preset.params != goal.params or preset.target_ratio == goal.target_ratio:
            continue
        if (preset.target_ratio > goal.target_ratio) == higher:
            choices.append(preset)
    return min(choices, key=lambda p: (abs(p.target_ratio - goal.target_ratio),
                                        p.preset_id, p.preset_version), default=None)


def adjust_plan(
    goal: GameGoal | dict,
    result: GameResult | dict,
    feedback: PatientFeedback | dict | None = None,
    *,
    candidate_presets: Sequence[GamePreset | dict] = (),
) -> PlanAdjustment:
    """传入 02、03a、可选的 03c。候选目录由服务端传入，不接受患者指定的档位。

    结构非法时抛出 pydantic.ValidationError，调用方应拒绝本次输入。
    返回值只描述一条建议。重复计算没有副作用，不会累计调档。
    """
    goal = GameGoal.model_validate(goal)
    result = GameResult.model_validate(result)
    report = PatientFeedback.model_validate(feedback) if feedback is not None else None
    actual = met = None

    def finish(action: Action, reason: str, preset: GamePreset | None = None) -> PlanAdjustment:
        proposal = None
        if preset is not None:
            proposal = TargetProposal(preset_id=preset.preset_id,
                                      preset_version=preset.preset_version,
                                      target_ratio=preset.target_ratio)
        return PlanAdjustment(
            session_id=goal.session_id, task_id=goal.task_id, result_id=result.result_id,
            game_id=goal.game_id, metric=goal.metric, target_ratio=goal.target_ratio,
            actual_ratio=actual, met=met, action=action, reason=reason, proposal=proposal,
        )

    # 1. 先确认三份数据都属于同一局。
    for record in (result, report):
        if record is not None and (record.session_id, record.task_id, record.game_id) != (
            goal.session_id, goal.task_id, goal.game_id
        ):
            return finish("check_data", "会话、任务或游戏编号不匹配，请核对数据。")
    if report and report.result_id != result.result_id:
        return finish("check_data", "自评与游戏成绩不是同一条记录。")

    # 2. 仅保留完整有效局的事实成绩。是否达标按原始分数比较。
    if (result.state == "completed" and result.exit_reason is None
            and result.metric == goal.metric and _valid_score(goal, result)):
        actual = result.numerator / result.denominator
        met = Decimal(str(result.numerator)) >= (
            Decimal(str(goal.target_ratio)) * Decimal(str(result.denominator))
        )

    # 3. 有成绩也不能跳过停止意愿、不适及自评检查。
    if result.exit_reason == "discomfort" or (report and report.new_or_worse_discomfort):
        return finish("pause", "有新出现或加重的不适，请暂停训练并联系医生。")
    if result.exit_reason == "user_request" or (report and report.wants_to_stop):
        return finish("pause", "患者要求停止，不生成下一次目标。")
    if result.state == "invalid" or result.exit_reason in ("signal_loss", "config_error"):
        return finish("check_data", "本局数据无效，请核对设备和游戏配置。")
    if result.state == "exited":
        return finish("pause", "本局提前结束，不评价是否达标。")
    if actual is None:
        return finish("check_data", "本局的计分指标、单位、有效时长或节拍数有误。")

    if report is None:
        return finish("ask_feedback", "这一局难度如何？有没有新出现或加重的不适？")
    if report.channel == "voice" and report.transcript_confirmed is not True:
        return finish("ask_feedback", "请先确认语音转写的内容是否准确。")
    if report.new_or_worse_discomfort is None:
        return finish("ask_feedback", "有没有新出现或加重的不适？")
    if report.difficulty is None:
        return finish("ask_feedback", "这一局感觉偏难、合适，还是偏容易？")

    # 4. 仅调整游戏评分线。这是演示规则，不能代替训练授权。
    if report.difficulty == "just_right":
        return finish("maintain", "患者认为难度合适，建议保留原评分目标。", goal)
    higher = report.difficulty == "easy"
    if higher and not met:
        return finish("check_data", "患者觉得容易但未达标，先核对任务理解和计分情况。")
    selected = _next_preset(goal, candidate_presets, higher)
    if selected is None:
        return finish("check_data", "没有可用的相邻评分预设，请核对候选目录。")
    if higher:
        return finish("raise_target", "本局已达标且患者觉得容易，建议下一局使用高一档评分目标。", selected)
    return finish("lower_target", "患者觉得偏难，建议下一局使用低一档评分目标。", selected)
