"""Validated HTTP inputs for baskets, orders and payment verification."""

import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Line(Strict):
    item: str = Field(min_length=1, max_length=90)
    qty: int = Field(ge=1, le=1_000_000)


class Basket(Strict):
    revision: int = Field(ge=0)
    items: list[Line] = Field(min_length=1, max_length=25)


class Mutation(Strict):
    revision: int = Field(ge=0)
    requestId: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,80}$")


class Create(Basket, Mutation):
    wording: str | None = Field(None, max_length=180)
    pickupName: str | None = Field(None, min_length=1, max_length=60)

    @field_validator("pickupName")
    @classmethod
    def pickup_name(cls, value):
        if value is None:
            return None
        if not value.strip() or any(unicodedata.category(c) in {"Cc", "Cs"} for c in value):
            raise ValueError("Enter a pickup name.")
        return " ".join(value.split())


class Step(Mutation):
    pin: str | None = Field(None, pattern=r"^[0-9]{4}$")


class Verify(Mutation):
    razorpay_order_id: str = Field(pattern=r"^order_[a-zA-Z0-9]{1,64}$")
    razorpay_payment_id: str = Field(pattern=r"^pay_[a-zA-Z0-9]{1,64}$")
    razorpay_signature: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
