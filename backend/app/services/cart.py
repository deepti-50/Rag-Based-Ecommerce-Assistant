"""Cart rules, shared by the REST API (routers/cart.py) and the assistant's tools."""
import logging
import uuid
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.cart import CartItem
from app.models.product import Product
from app.schemas.cart import CartItemOut, CartOut
from app.services.errors import ServiceError

logger = logging.getLogger("app.cart")


async def build_cart(db: AsyncSession, user_id: uuid.UUID) -> CartOut:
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


async def _buyable_product(db: AsyncSession, product_id: uuid.UUID) -> Product:
    product = await db.get(Product, product_id)
    if not product or not product.is_active:
        raise ServiceError(404, "Product not found")
    if product.stock_quantity == 0:
        raise ServiceError(409, "Out of stock")
    return product


async def add_item(db: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID, quantity: int) -> CartOut:
    """Add a product; adding one that is already in the cart increases its quantity."""
    product = await _buyable_product(db, product_id)
    # Atomic upsert: two simultaneous adds both count, and never hit the unique constraint.
    stmt = pg_insert(CartItem).values(user_id=user_id, product_id=product.id, quantity=quantity)
    stmt = stmt.on_conflict_do_update(
        constraint="unique_user_product_cart",
        set_={"quantity": CartItem.quantity + quantity},
    ).returning(CartItem.quantity)
    new_qty = await db.scalar(stmt)
    if new_qty > product.stock_quantity:
        error = ServiceError(409, f"Only {product.stock_quantity} in stock")  # build before rollback expires `product`
        await db.rollback()                                                   # undo the add
        raise error
    await db.commit()
    logger.info("cart add product=%s qty=%s total_in_cart=%s", product.id, quantity, new_qty)
    return await build_cart(db, user_id)


async def set_quantity(db: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID, quantity: int) -> CartOut:
    item = await db.scalar(select(CartItem).where(CartItem.user_id == user_id, CartItem.product_id == product_id))
    if not item:
        raise ServiceError(404, "Item is not in your cart")
    product = await _buyable_product(db, product_id)
    if quantity > product.stock_quantity:
        raise ServiceError(409, f"Only {product.stock_quantity} in stock")
    item.quantity = quantity
    await db.commit()
    return await build_cart(db, user_id)


async def remove_item(db: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID) -> CartOut:
    result = await db.execute(delete(CartItem).where(CartItem.user_id == user_id, CartItem.product_id == product_id))
    if result.rowcount == 0:
        raise ServiceError(404, "Item is not in your cart")
    await db.commit()
    return await build_cart(db, user_id)


async def clear(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(delete(CartItem).where(CartItem.user_id == user_id))
    await db.commit()
