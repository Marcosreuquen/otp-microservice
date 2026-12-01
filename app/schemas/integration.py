from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, TypeAdapter, model_validator


class EndUser(BaseModel):
    external_user_id: str = Field(min_length=1, max_length=128, pattern=r"^\S(?:.*\S)?$")


class TotpCode(EndUser):
    code: str = Field(pattern=r"^\d{6}$")


class ChallengeRequest(EndUser):
    channel: Literal["email", "sms", "whatsapp"]
    destination: str = Field(min_length=3, max_length=254)

    @model_validator(mode="after")
    def valid_destination(self) -> Self:
        if self.channel == "email":
            self.destination = str(TypeAdapter(EmailStr).validate_python(self.destination))
        elif not (
            self.destination.startswith("+")
            and self.destination[1:].isdigit()
            and 8 <= len(self.destination) <= 16
        ):
            raise ValueError("Phone numbers must use E.164 format")
        return self


class ChallengeVerify(EndUser):
    challenge_id: UUID
    code: str = Field(pattern=r"^\d{6}$")
