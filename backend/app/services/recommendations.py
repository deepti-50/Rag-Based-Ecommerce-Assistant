"""
Product recommendations from what the customer actually does.

Signals: categories of past (non-cancelled) orders, plus any favourite categories saved in
user_preferences. Candidates are in-stock, well-rated products from those categories that the
customer hasn't already bought or put in the cart. No history -> top-rated products overall.
"""
import uuid
from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.cart import CartItem
from app.models.order import Order, OrderItem
from app.models.preference import UserPreference
from app.models.product import Category, Product


async def recommend(db: AsyncSession, user_id: uuid.UUID, limit: int = 5) -> tuple[str, list[Product]]:
    bought = (await db.execute(
        select(OrderItem.product_id, Product.category_id)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Product, Product.id == OrderItem.product_id)
        .where(Order.user_id == user_id, Order.status != "cancelled")
    )).all()
    in_cart = set((await db.scalars(select(CartItem.product_id).where(CartItem.user_id == user_id))).all())
    exclude = {pid for pid, _ in bought} | in_cart

    weights: Counter = Counter(cid for _, cid in bought if cid)
    pref = await db.scalar(select(UserPreference).where(UserPreference.user_id == user_id))
    favourite_slugs = list(pref.favorite_categories or []) if pref else []
    if favourite_slugs:
        for cid in (await db.scalars(select(Category.id).where(Category.slug.in_(favourite_slugs)))).all():
            weights[cid] += 1

    base = (select(Product).options(selectinload(Product.category))
            .where(Product.is_active.is_(True), Product.stock_quantity > 0))
    if exclude:
        base = base.where(Product.id.not_in(exclude))

    picked: list[Product] = []
    for cid, _ in weights.most_common():
        rows = (await db.scalars(
            base.where(Product.category_id == cid).order_by(Product.avg_rating.desc(), Product.price, Product.id).limit(limit)
        )).all()
        picked.extend(rows)
        if len(picked) >= limit:
            break
    if picked:
        names = (await db.scalars(select(Category.name).where(Category.id.in_(list(weights))))).all()
        return f"Based on your order history and preferences ({', '.join(sorted(names))})", picked[:limit]

    top = (await db.scalars(base.order_by(Product.avg_rating.desc(), Product.id).limit(limit))).all()
    reason = ("Top-rated products (nothing new in your usual categories)" if weights
              else "Top-rated products (no order history yet)")
    return reason, list(top)
