"""Request/response shapes for the shopping cart."""
import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

MAX_QTY_PER_ITEM = 99


class CartAdd(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(default=1, ge=1, le=MAX_QTY_PER_ITEM)


class CartSetQuantity(BaseModel):
    quantity: int = Field(ge=1, le=MAX_QTY_PER_ITEM)


class CartProduct(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    price: Decimal
    image_url: str | None
    stock_quantity: int
    is_active: bool


class CartItemOut(BaseModel):
    product: CartProduct
    quantity: int
    line_total: Decimal
    # False when the product was deactivated or stock dropped below what's in the cart.
    # Such lines are shown (so the user knows) but left out of the subtotal.
    available: bool
    note: str | None = None


class CartOut(BaseModel):
    items: list[CartItemOut]
    item_count: int          # total units, for the badge on the cart button
    subtotal: Decimal
