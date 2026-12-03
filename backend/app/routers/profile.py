import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import TokenData
from app.models.user import User
from app.schemas.profile import ProfileOut, ProfileUpdate

router = APIRouter(prefix="/profile", tags=["Profile"])
logger = logging.getLogger("app.profile")


def profile_out(user: User) -> ProfileOut:
    return ProfileOut(id=user.id, email=user.email, full_name=user.full_name, phone=user.phone,
                      address=user.address or None)


async def _user(db: AsyncSession, current: TokenData) -> User:
    user = await db.get(User, uuid.UUID(current.user_id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.get("", response_model=ProfileOut)
async def get_profile(db: AsyncSession = Depends(get_db), current: TokenData = Depends(get_current_user)):
    return profile_out(await _user(db, current))


@router.patch("", response_model=ProfileOut)
async def update_profile(
    body: ProfileUpdate, db: AsyncSession = Depends(get_db), current: TokenData = Depends(get_current_user),
):
    """Change name, phone or saved shipping address. Only the fields you send are changed."""
    user = await _user(db, current)
    changes = body.model_dump(exclude_unset=True)
    if "full_name" in changes and changes["full_name"] is not None:
        user.full_name = changes["full_name"].strip()
    if "phone" in changes:
        user.phone = changes["phone"]
    if changes.get("address") is not None:
        user.address = body.address.model_dump(exclude_none=True)
    await db.commit()
    logger.info("profile updated fields=%s", ",".join(changes) or "-")
    return profile_out(await _user(db, current))
