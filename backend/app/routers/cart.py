import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import TokenData
from app.schemas.cart import CartAdd, CartOut, CartSetQuantity
from app.services import cart as cart_service

router = APIRouter(prefix="/cart", tags=["Cart"])


def _uid(user: TokenData) -> uuid.UUID:
    return uuid.UUID(user.user_id)


@router.get("", response_model=CartOut)
async def view_cart(db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    return await cart_service.build_cart(db, _uid(user))


@router.post("/items", response_model=CartOut)
async def add_to_cart(body: CartAdd, db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    """Add a product. Adding one that's already in the cart increases its quantity."""
    return await cart_service.add_item(db, _uid(user), body.product_id, body.quantity)


@router.patch("/items/{product_id}", response_model=CartOut)
async def set_quantity(
    product_id: uuid.UUID, body: CartSetQuantity,
    db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user),
):
    """Set the exact quantity of a line already in the cart."""
    return await cart_service.set_quantity(db, _uid(user), product_id, body.quantity)


@router.delete("/items/{product_id}", response_model=CartOut)
async def remove_from_cart(
    product_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user),
):
    return await cart_service.remove_item(db, _uid(user), product_id)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear_cart(db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    await cart_service.clear(db, _uid(user))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
