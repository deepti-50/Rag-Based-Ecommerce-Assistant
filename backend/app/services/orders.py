"""
Placing and cancelling orders. Shared by the REST API and the assistant's tools.

The money/stock rules live here and only here:
  * checkout is ONE transaction: lock the products, check stock, deduct stock, create the order,
    empty the cart. Either all of it happens or none of it does.
  * products are locked in id order (SELECT ... FOR UPDATE), so two shoppers fighting over the last
    item are serialised (one wins, one gets "out of stock") and can never deadlock.
  * prices are copied onto the order lines, so later price changes don't rewrite history.
"""
import logging
import uuid
from decimal import Decimal

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import metrics
from app.models.cart import CartItem
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.user import User
from app.schemas.orders import OrderItemOut, OrderOut
from app.schemas.profile import Address
from app.services.errors import ServiceError

logger = logging.getLogger("app.orders")

FREE_SHIPPING_FROM = Decimal("999")   # keep in sync with app/knowledge/shipping.md
SHIPPING_FEE = Decimal("49")
CANCELLABLE_STATUSES = {"pending", "confirmed"}   # once it ships, it can't be cancelled


def shipping_cost(subtotal: Decimal) -> Decimal:
    return Decimal("0") if subtotal >= FREE_SHIPPING_FROM else SHIPPING_FEE


def money(value) -> Decimal:
    """Always 2 decimals ("49.00", never "49"), so every money field in every response looks the same."""
    return Decimal(value or 0).quantize(Decimal("0.01"))


def order_to_out(o: Order) -> OrderOut:
    subtotal = sum((i.total_price for i in o.items), Decimal("0"))
    return OrderOut(
        id=o.id, status=o.status, payment_status=o.payment_status or "",
        subtotal=money(subtotal), shipping_cost=money(o.shipping_cost), tax_amount=money(o.tax_amount),
        total_amount=money(o.total_amount), shipping_address=o.shipping_address, created_at=o.created_at,
        can_cancel=o.status in CANCELLABLE_STATUSES,
        items=[OrderItemOut(product_id=i.product_id, name=i.product.name, quantity=i.quantity,
                            unit_price=money(i.unit_price), total_price=money(i.total_price)) for i in o.items],
    )


def _order_query():
    return select(Order).options(selectinload(Order.items).selectinload(OrderItem.product))


async def load_order(db: AsyncSession, user_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    # Filtering by user_id means someone else's order id is simply "not found" (never 403: don't confirm it exists).
    order = await db.scalar(_order_query().where(Order.id == order_id, Order.user_id == user_id))
    if not order:
        raise ServiceError(404, "Order not found")
    return order


async def list_orders(db: AsyncSession, user_id: uuid.UUID, limit: int = 50) -> list[Order]:
    rows = await db.scalars(
        _order_query().where(Order.user_id == user_id).order_by(Order.created_at.desc()).limit(limit)
    )
    return list(rows.all())


def resolve_address(user: User, provided: dict | None) -> dict:
    raw = provided or user.address or None
    try:
        return Address.model_validate(raw or {}).model_dump(exclude_none=True)
    except ValidationError:
        raise ServiceError(400, "A complete shipping address is needed (line1, city, state, 6-digit pincode). "
                                "Add it to your profile or send it with the order.")


async def checkout(db: AsyncSession, user_id: uuid.UUID, shipping_address: dict | None = None) -> uuid.UUID:
    """Turn the user's cart into an order. Returns the new order id."""
    user = await db.get(User, user_id)
    address = resolve_address(user, shipping_address)

    cart_rows = (await db.scalars(
        select(CartItem).where(CartItem.user_id == user_id).order_by(CartItem.product_id)
    )).all()
    if not cart_rows:
        raise ServiceError(400, "Your cart is empty")

    # Lock every product in the cart (id order = no deadlocks) so stock can't change under us.
    products = {p.id: p for p in (await db.scalars(
        select(Product).where(Product.id.in_([c.product_id for c in cart_rows]))
        .order_by(Product.id).with_for_update()
    )).all()}

    problems = []
    for c in cart_rows:
        p = products[c.product_id]
        if not p.is_active:
            problems.append(f"'{p.name}' is no longer available")
        elif p.stock_quantity < c.quantity:
            problems.append(f"'{p.name}' is out of stock" if p.stock_quantity == 0
                            else f"only {p.stock_quantity} of '{p.name}' left (you have {c.quantity} in the cart)")
    if problems:
        metrics.ORDERS.labels("rejected_stock").inc()
        await db.rollback()
        raise ServiceError(409, "Can't place the order: " + "; ".join(problems) + ". Update your cart and try again.")

    subtotal = Decimal("0")
    order = Order(user_id=user_id, status="confirmed", payment_status="pay_on_delivery",
                  shipping_address=address, total_amount=0)
    for c in cart_rows:
        p = products[c.product_id]
        line = p.price * c.quantity
        subtotal += line
        p.stock_quantity -= c.quantity
        order.items.append(OrderItem(product_id=p.id, quantity=c.quantity, unit_price=p.price, total_price=line))
    order.shipping_cost = shipping_cost(subtotal)
    order.tax_amount = Decimal("0")                      # prices are tax-inclusive
    order.total_amount = subtotal + order.shipping_cost
    db.add(order)
    for c in cart_rows:
        await db.delete(c)
    await db.commit()
    metrics.ORDERS.labels("placed").inc()
    logger.info("order placed order=%s items=%d total=%s", order.id, len(cart_rows), order.total_amount)
    return order.id


async def cancel(db: AsyncSession, user_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    """Cancel an order that hasn't shipped, and put its items back in stock."""
    order = await db.scalar(
        select(Order).options(selectinload(Order.items))
        .where(Order.id == order_id, Order.user_id == user_id).with_for_update()
    )
    if not order:
        raise ServiceError(404, "Order not found")
    if order.status == "cancelled":
        raise ServiceError(409, "This order is already cancelled")
    if order.status not in CANCELLABLE_STATUSES:
        raise ServiceError(409, f"This order is already {order.status} and can no longer be cancelled. "
                                "You can return it after delivery instead.")

    products = (await db.scalars(
        select(Product).where(Product.id.in_([i.product_id for i in order.items]))
        .order_by(Product.id).with_for_update()
    )).all()
    by_id = {p.id: p for p in products}
    for i in order.items:
        by_id[i.product_id].stock_quantity += i.quantity
    order.status = "cancelled"
    order.payment_status = "refund_pending" if order.payment_status == "paid" else "not_charged"
    await db.commit()
    metrics.ORDERS.labels("cancelled").inc()
    logger.info("order cancelled order=%s", order_id)
    return await load_order(db, user_id, order_id)
