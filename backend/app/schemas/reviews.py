"""Request/response shapes for product reviews."""
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    review_text: str | None = Field(default=None, max_length=1000)


class ReviewOut(BaseModel):
    id: uuid.UUID
    rating: int
    review_text: str | None
    reviewer: str            # "Alice S." only: never an email
    created_at: datetime | None


class ReviewPage(BaseModel):
    items: list[ReviewOut]
    total: int
    average: float
    distribution: dict[str, int]   # {"1": 0, ..., "5": 3}: how many reviews gave each star rating
    limit: int
    offset: int
