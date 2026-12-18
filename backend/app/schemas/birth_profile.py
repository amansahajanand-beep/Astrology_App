import uuid
from datetime import date, datetime, time
from typing import Literal
from zoneinfo import available_timezones

from pydantic import BaseModel, Field, field_validator


class BirthProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    gender: Literal["male", "female", "other"] | None = None
    date_of_birth: date
    time_of_birth: time
    time_accuracy: Literal["exact", "approx", "unknown"] = "exact"
    place_name: str = Field(min_length=1, max_length=200)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    timezone: str = Field(description="IANA timezone name at the birthplace, e.g. Asia/Kolkata")
    # Only needed when the local time occurred twice (DST fall-back): 0 = first, 1 = second.
    ambiguous_time_fold: Literal[0, 1] | None = None
    is_default: bool = False

    @field_validator("timezone")
    @classmethod
    def tz_known(cls, v: str) -> str:
        if v not in available_timezones():
            raise ValueError("unknown IANA timezone")
        return v

    @field_validator("date_of_birth")
    @classmethod
    def not_future(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("date of birth cannot be in the future")
        if v.year < 1800:
            raise ValueError("date of birth is too far in the past")
        return v


class BirthProfileOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    name: str
    gender: str | None
    date_of_birth: date
    time_of_birth: time
    time_accuracy: str
    place_name: str
    latitude: float
    longitude: float
    timezone: str
    utc_offset_minutes: int
    birth_datetime_utc: datetime
    is_default: bool
    created_at: datetime
