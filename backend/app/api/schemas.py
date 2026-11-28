"""Request and response models of the HTTP API."""

import uuid
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

StageName = Literal["anonymous", "totp_required", "totp_setup_required", "authenticated"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(_Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


class TotpCodeRequest(_Strict):
    code: str = Field(min_length=6, max_length=12)


class SecondFactorRequest(_Strict):
    code: str | None = Field(default=None, min_length=6, max_length=12)
    recovery_code: str | None = Field(default=None, min_length=16, max_length=32)

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if (self.code is None) == (self.recovery_code is None):
            msg = "Entweder code oder recovery_code angeben."
            raise ValueError(msg)
        return self


class StageResponse(BaseModel):
    stage: StageName


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    roles: list[str]
    areas: list[str]


class SessionResponse(BaseModel):
    stage: StageName
    csrf_token: str | None = None
    user: UserResponse | None = None


class TotpSetupResponse(BaseModel):
    otpauth_uri: str
    secret: str
    qr_svg_data_uri: str


class RecoveryCodesResponse(BaseModel):
    stage: StageName = "authenticated"
    recovery_codes: list[str]
