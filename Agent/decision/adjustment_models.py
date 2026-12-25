"""单局调整的数据结构。02、03a 沿用团队 v0.3，03c 是患者回复草案。"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False,
                              frozen=True, revalidate_instances="always")


Identifier = Annotated[str, Field(min_length=1, pattern=r"^\S+$")]
Ratio = Annotated[float, Field(ge=0, le=1)]
Positive = Annotated[int, Field(gt=0)]
Game = Literal["balloon_flight", "rhythm_training"]
Metric = Literal["in_band_time_ratio", "release_hit_ratio"]


class BalloonParams(Record):
    band_min: Ratio
    band_max: Ratio
    duration_s: Positive

    @model_validator(mode="after")
    def check_band(self) -> Self:
        if self.band_min >= self.band_max:
            raise ValueError("目标带上界必须大于下界")
        return self


class RhythmParams(Record):
    bpm: Positive
    beat_count: Positive
    event: Literal["release"]
    window_ms: Positive


class GamePreset(Record):
    game_id: Game
    preset_id: Identifier
    preset_version: Identifier
    goal: Literal["steady_hold", "timed_release"]
    metric: Metric
    operator: Literal["gte"]
    target_ratio: Ratio
    params: BalloonParams | RhythmParams

    @model_validator(mode="after")
    def check_game(self) -> Self:
        if self.game_id == "balloon_flight":
            expected = ("steady_hold", "in_band_time_ratio", BalloonParams)
        else:
            expected = ("timed_release", "release_hit_ratio", RhythmParams)
        if (self.goal, self.metric, type(self.params)) != expected:
            raise ValueError("游戏、动作、计分指标与参数不匹配")
        return self


class GameGoal(GamePreset):
    session_id: Identifier
    task_id: Identifier
    instruction: str


class RoundRef(Record):
    session_id: Identifier
    task_id: Identifier
    game_id: Game
    result_id: Identifier


class GameResult(RoundRef):
    state: Literal["completed", "exited", "invalid"]
    metric: Metric
    unit: Literal["s", "beats"]
    numerator: float | None
    denominator: float | None
    exit_reason: Identifier | None


class PatientFeedback(RoundRef):
    """03c 由平台录入，未回答不适问题时必须保持未知。"""
    channel: Literal["text", "voice"]
    transcript_confirmed: bool | None = None
    difficulty: Literal["easy", "just_right", "hard"] | None = None
    new_or_worse_discomfort: bool | None = None
    wants_to_stop: bool = False


Action = Literal["check_data", "pause", "ask_feedback",
                 "maintain", "raise_target", "lower_target"]


class TargetProposal(Record):
    preset_id: Identifier
    preset_version: Identifier
    target_ratio: Ratio


class PlanAdjustment(RoundRef):
    metric: Metric
    target_ratio: Ratio
    actual_ratio: Ratio | None
    met: bool | None
    action: Action
    reason: str
    proposal: TargetProposal | None = None
    # 候选建议不等于新的 02 任务。此模块永远不能授权开局。
    can_dispatch: Literal[False] = False
