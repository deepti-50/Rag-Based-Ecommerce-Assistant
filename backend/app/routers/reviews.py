import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import TokenData
from app.schemas.reviews import ReviewIn, ReviewOut, ReviewPage
from app.services import reviews as review_service

router = APIRouter(prefix="/products/{product_id}/reviews", tags=["Reviews"])


@router.get("", response_model=ReviewPage)
async def list_reviews(
    product_id: uuid.UUID,
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Public: reviews (newest first) plus the average and the count per star rating."""
    return await review_service.list_reviews(db, product_id, limit, offset)


@router.get("/mine", response_model=ReviewOut)
async def my_review(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    return await review_service.my_review(db, uuid.UUID(user.user_id), product_id)


@router.put("", response_model=ReviewOut)
async def write_review(
    product_id: uuid.UUID, body: ReviewIn,
    db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user),
):
    """Create your review, or replace it if you already wrote one. Only buyers of the product can review it."""
    return await review_service.save_review(db, uuid.UUID(user.user_id), product_id, body.rating, body.review_text)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_review(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: TokenData = Depends(get_current_user)):
    await review_service.delete_review(db, uuid.UUID(user.user_id), product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
