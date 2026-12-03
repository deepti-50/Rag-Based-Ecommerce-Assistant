import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import TokenData
from app.schemas.orders import CheckoutRequest, OrderOut
from app.services import orders as order_service

router = APIRouter(prefix="/orders", tags=["Orders"])


def _uid(user: TokenData) -> uuid.UUID:
    return uuid.UUID(user.user_id)


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def place_order(
    body: CheckoutRequest | None = None,
    db: AsyncSession = Depends(get_db),
    user: TokenData = Depends(get_current_user),
):
    """Checkout: turns your cart into an order (stock is reserved atomically). Pay on delivery."""
    address = body.shipping_address.model_dump(exclude_none=True) if body and body.shipping_address else None
    order_id = await order_service.checkout(db, _uid(user), address)
    return order_service.order_to_out(await order_service.load_order(db, _uid(user), order_id))


@router.get("", response_model=list[OrderOut])
async def my_orders(db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    return [order_service.order_to_out(o) for o in await order_service.list_orders(db, _uid(user))]


@router.get("/{order_id}", response_model=OrderOut)
async def get_order(order_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    return order_service.order_to_out(await order_service.load_order(db, _uid(user), order_id))


@router.post("/{order_id}/cancel", response_model=OrderOut)
async def cancel_order(order_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    """Cancel an order that hasn't shipped yet; its items go back in stock."""
    return order_service.order_to_out(await order_service.cancel(db, _uid(user), order_id))
