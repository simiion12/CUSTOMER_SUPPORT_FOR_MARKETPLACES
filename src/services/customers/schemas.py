from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic_extra_types.phone_numbers import PhoneNumberValidator

E164Phone = Annotated[str, PhoneNumberValidator(default_region="RO", number_format="E164")]


class WhatsAppPhoneIn(BaseModel):
    whatsapp_phone: E164Phone | None


class CustomerPhoneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    customer_id: UUID = Field(validation_alias="id")
    phone: str
    whatsapp_phone: str | None
