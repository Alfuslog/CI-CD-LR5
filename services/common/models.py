"""Pydantic-модели, общие для контрактов."""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class MoneyIn(BaseModel):
    value: float = Field(ge=0)
    currency: str = Field(default="RUB", pattern=r"^[A-Z]{3}$")


class AddressIn(BaseModel):
    city: str = Field(min_length=1, max_length=100)
    street: str = Field(min_length=1, max_length=200)
    house: str = Field(min_length=1, max_length=20)
    apartment: str | None = Field(default=None, max_length=20)
    entrance: str | None = Field(default=None, max_length=20)
    floor: str | None = Field(default=None, max_length=20)
    comment: str | None = Field(default=None, max_length=500)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class OrderItemIn(BaseModel):
    menuItemId: int
    quantity: int = Field(ge=1, le=20)


class CreateOrderIn(BaseModel):
    restaurantId: str
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)
    deliveryAddress: AddressIn
    customerPhone: str = Field(pattern=r"^\+7[0-9]{10}$")
    promoCode: str | None = Field(default=None, min_length=2, max_length=32)
    paymentMethod: str = Field(default="CARD", pattern=r"^(CARD|SBP)$")
    comment: str | None = Field(default=None, max_length=500)

    @field_validator("restaurantId")
    @classmethod
    def restaurant_id(cls, value: str) -> str:
        return value
