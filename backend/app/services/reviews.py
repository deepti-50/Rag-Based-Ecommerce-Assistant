"""
Product reviews.

Rules: only someone who actually bought the product (a non-cancelled order) can review it; one review per
person per product (sending it again replaces it); the product's avg_rating is recomputed from the reviews on
every change, so the catalog's rating can never drift from the real data.
"""
import logging
import uuid

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.review import ProductReview
from app.models.user import User
from app.schemas.reviews import ReviewOut, ReviewPage
from app.services.errors import ServiceError

logger = logging.getLogger("app.reviews")


def reviewer_name(full_name: str) -> str:
    """'Alice Sharma' -> 'Alice S.'  (enough to look human, not enough to identify someone)."""
    parts = (full_name or "").split()
    if not parts:
        return "Customer"
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0].upper()}."


def _out(review: ProductReview, full_name: str) -> ReviewOut:
    return ReviewOut(id=review.id, rating=review.rating, review_text=review.review_text,
                     reviewer=reviewer_name(full_name), created_at=review.created_at)


async def _active_product(db: AsyncSession, product_id: uuid.UUID) -> Product:
    product = await db.get(Product, product_id)
    if not product or not product.is_active:
        raise ServiceError(404, "Product not found")
    return product


async def _recompute_rating(db: AsyncSession, product_id: uuid.UUID) -> None:
    avg = await db.scalar(select(func.avg(ProductReview.rating)).where(ProductReview.product_id == product_id))
    await db.execute(
        Product.__table__.update().where(Product.id == product_id).values(avg_rating=round(float(avg or 0), 2))
    )


async def has_purchased(db: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID) -> bool:
    return bool(await db.scalar(select(exists().where(
        Order.user_id == user_id, Order.status != "cancelled",
        OrderItem.order_id == Order.id, OrderItem.product_id == product_id,
    ))))


async def save_review(db: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID,
                      rating: int, text: str | None) -> ReviewOut:
    await _active_product(db, product_id)
    if not await has_purchased(db, user_id, product_id):
        raise ServiceError(403, "Only customers who bought this product can review it")
    text = (text or "").strip() or None
    stmt = pg_insert(ProductReview).values(user_id=user_id, product_id=product_id, rating=rating, review_text=text)
    stmt = stmt.on_conflict_do_update(
        constraint="unique_user_product_review", set_={"rating": rating, "review_text": text},
    ).returning(ProductReview)
    review = (await db.execute(stmt)).scalar_one()
    await _recompute_rating(db, product_id)
    await db.commit()
    logger.info("review saved product=%s rating=%s", product_id, rating)
    user = await db.get(User, user_id)
    return _out(review, user.full_name)


async def my_review(db: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID) -> ReviewOut:
    review = await db.scalar(select(ProductReview).where(
        ProductReview.user_id == user_id, ProductReview.product_id == product_id))
    if not review:
        raise ServiceError(404, "You haven't reviewed this product")
    return _out(review, (await db.get(User, user_id)).full_name)


async def delete_review(db: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID) -> None:
    review = await db.scalar(select(ProductReview).where(
        ProductReview.user_id == user_id, ProductReview.product_id == product_id))
    if not review:
        raise ServiceError(404, "You haven't reviewed this product")
    await db.delete(review)
    await db.flush()
    await _recompute_rating(db, product_id)
    await db.commit()
    logger.info("review deleted product=%s", product_id)


async def list_reviews(db: AsyncSession, product_id: uuid.UUID, limit: int, offset: int) -> ReviewPage:
    await _active_product(db, product_id)
    rows = (await db.execute(
        select(ProductReview, User.full_name).join(User, User.id == ProductReview.user_id)
        .where(ProductReview.product_id == product_id)
        .order_by(ProductReview.created_at.desc(), ProductReview.id).limit(limit).offset(offset)
    )).all()
    counts = dict((await db.execute(
        select(ProductReview.rating, func.count()).where(ProductReview.product_id == product_id)
        .group_by(ProductReview.rating))).all())
    total = sum(counts.values())
    average = round(sum(r * c for r, c in counts.items()) / total, 2) if total else 0.0
    return ReviewPage(items=[_out(r, name) for r, name in rows], total=total, average=average,
                      distribution={str(star): counts.get(star, 0) for star in range(1, 6)},
                      limit=limit, offset=offset)
