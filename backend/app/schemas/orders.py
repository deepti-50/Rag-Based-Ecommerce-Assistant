"""Request/response shapes for orders."""
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.schemas.profile import Address


class CheckoutRequest(BaseModel):
    shipping_address: Address | None = None   # omit to use the address saved on the profile


class OrderItemOut(BaseModel):
    product_id: uuid.UUID
    name: str
    quantity: int
    unit_price: Decimal
    total_price: Decimal


class OrderOut(BaseModel):
    id: uuid.UUID
    status: str
    payment_status: str
    subtotal: Decimal
    shipping_cost: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    shipping_address: dict
    created_at: datetime | None
    can_cancel: bool
    items: list[OrderItemOut]
