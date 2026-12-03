import logging
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import TokenData
from app.models.cart import CartItem
from app.models.product import Product
from app.schemas.cart import CartAdd, CartItemOut, CartOut, CartSetQuantity

router = APIRouter(prefix="/cart", tags=["Cart"])
logger = logging.getLogger("app.cart")


def _user_id(user: TokenData) -> uuid.UUID:
    return uuid.UUID(user.user_id)


async def _build_cart(db: AsyncSession, user_id: uuid.UUID) -> CartOut:
    rows = (await db.scalars(
        select(CartItem)
        .options(selectinload(CartItem.product))
        .where(CartItem.user_id == user_id)
        .order_by(CartItem.added_at, CartItem.id)
    )).all()

    items, subtotal, count = [], Decimal("0"), 0
    for row in rows:
        p = row.product
        note = None
        if not p.is_active:
            note = "No longer available"
        elif p.stock_quantity == 0:
            note = "Out of stock"
        elif row.quantity > p.stock_quantity:
            note = f"Only {p.stock_quantity} left"
        available = note is None
        line_total = p.price * row.quantity
        if available:
            subtotal += line_total
            count += row.quantity
        items.append(CartItemOut(product=p, quantity=row.quantity, line_total=line_total,
                                 available=available, note=note))
    return CartOut(items=items, item_count=count, subtotal=subtotal)


async def _get_buyable_product(db: AsyncSession, product_id: uuid.UUID) -> Product:
    product = await db.get(Product, product_id)
    if not product or not product.is_active:
        raise HTTPException(status_code=404, detail="Product not found")
    if product.stock_quantity == 0:
        raise HTTPException(status_code=409, detail="Out of stock")
    return product


def _stock_error(product: Product) -> HTTPException:
    return HTTPException(status_code=409, detail=f"Only {product.stock_quantity} in stock")


@router.get("", response_model=CartOut)
async def view_cart(db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    return await _build_cart(db, _user_id(user))


@router.post("/items", response_model=CartOut)
async def add_to_cart(
    body: CartAdd,
    db: AsyncSession = Depends(get_db),
    user: TokenData = Depends(get_current_user),
):
    """Add a product. Adding one that's already in the cart increases its quantity."""
    uid = _user_id(user)
    product = await _get_buyable_product(db, body.product_id)

    # Atomic upsert: two simultaneous adds both count, and never hit the unique constraint.
    stmt = pg_insert(CartItem).values(user_id=uid, product_id=product.id, quantity=body.quantity)
    stmt = stmt.on_conflict_do_update(
        constraint="unique_user_product_cart",
        set_={"quantity": CartItem.quantity + body.quantity},
    ).returning(CartItem.quantity)
    new_qty = await db.scalar(stmt)
    if new_qty > product.stock_quantity:
        error = _stock_error(product)   # build before rollback: rollback expires `product`
        await db.rollback()             # undo the add: can't hold more than we have
        raise error
    await db.commit()
    logger.info("cart add product=%s qty=%s total_in_cart=%s", product.id, body.quantity, new_qty)
    return await _build_cart(db, uid)


@router.patch("/items/{product_id}", response_model=CartOut)
async def set_quantity(
    product_id: uuid.UUID,
    body: CartSetQuantity,
    db: AsyncSession = Depends(get_db),
    user: TokenData = Depends(get_current_user),
):
    """Set the exact quantity of a line already in the cart."""
    uid = _user_id(user)
    item = await db.scalar(select(CartItem).where(CartItem.user_id == uid, CartItem.product_id == product_id))
    if not item:
        raise HTTPException(status_code=404, detail="Item is not in your cart")
    product = await _get_buyable_product(db, product_id)
    if body.quantity > product.stock_quantity:
        raise _stock_error(product)
    item.quantity = body.quantity
    await db.commit()
    return await _build_cart(db, uid)


@router.delete("/items/{product_id}", response_model=CartOut)
async def remove_from_cart(
    product_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: TokenData = Depends(get_current_user),
):
    uid = _user_id(user)
    result = await db.execute(delete(CartItem).where(CartItem.user_id == uid, CartItem.product_id == product_id))
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Item is not in your cart")
    await db.commit()
    return await _build_cart(db, uid)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear_cart(db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    await db.execute(delete(CartItem).where(CartItem.user_id == _user_id(user)))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
