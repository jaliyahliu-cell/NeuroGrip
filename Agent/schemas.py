from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, computed_field

# define the patient data model
class PatientData(BaseModel):
    model_config = ConfigDict(
        strict = True,
        extra = "forbid"
    )
    
    age: Optional[int]
    diagnosis: Optional[str]
    affected_hand: Optional[str]
    symptoms: list[str]
    disease_duration: Optional[str]
    doctor_advice: Optional[str]
    rehabilitation_goal: Optional[str]


class SafetyStatus(str, Enum):
    EMERGENCY = "emergency"
    URGENT = "urgent"
    PAUSE = "pause"
    NEED_INFO = "need_info"
    READY_FOR_DRAFT = "ready_for_draft"


class SafetyResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: SafetyStatus
    codes: tuple[str, ...]
    reasons: tuple[str, ...]
    missing_fields: tuple[str, ...] = ()
    can_dispatch: Literal[False] = False

    @computed_field
    @property
    def can_generate_draft(self) -> bool:
        return self.status is SafetyStatus.READY_FOR_DRAFT
