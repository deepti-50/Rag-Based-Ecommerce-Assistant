"""Shapes for the customer profile and the shipping address."""
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

PHONE_PATTERN = r"^\+?[0-9]{10,13}$"


class Address(BaseModel):
    line1: str = Field(min_length=3, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    pincode: str = Field(pattern=r"^[0-9]{6}$", description="6-digit Indian PIN code")

    @field_validator("line1", "line2", "city", "state")
    @classmethod
    def strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    full_name: str
    phone: str | None
    address: Address | None


class ProfileUpdate(BaseModel):
    """Partial update: only the fields you send are changed. Email can't be changed here."""
    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    phone: str | None = Field(default=None, pattern=PHONE_PATTERN)
    address: Address | None = None
