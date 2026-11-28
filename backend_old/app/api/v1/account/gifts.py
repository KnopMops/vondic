import re
import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from app.core.deps import get_async_db, get_current_user, get_current_admin_user
from app.models.gift_catalog import GiftCatalog
from app.models.user import User

gifts_router = APIRouter(prefix="/api/v1/gifts", tags=["Gifts"])
users_gift_router = APIRouter(prefix="/api/v1/users", tags=["Gifts"])


class GiftCreateSchema(BaseModel):
    name: str
    price: int = 0
    icon: Optional[str] = None
    description: Optional[str] = None
    image_url: Optional[str] = None
    total_supply: Optional[int] = None


class GiftSendSchema(BaseModel):
    gift_id: str
    recipient_id: str
    message: Optional[str] = None


@gifts_router.get("")
@gifts_router.get("/")
async def list_gifts(db=Depends(get_async_db)):
    res = await db.execute(select(GiftCatalog).order_by(GiftCatalog.price.asc()))
    gifts = res.scalars().all()
    return [g.to_dict() for g in gifts]


@gifts_router.post("/admin/create", status_code=status.HTTP_201_CREATED)
async def create_gift(
    payload: GiftCreateSchema,
    admin_user=Depends(get_current_admin_user),
    db=Depends(get_async_db)
):
    gid = re.sub(r"\s+", "_", payload.name.strip().lower())
    gid = re.sub(r"[^a-z0-9_]+", "", gid) or "gift"

    res = await db.execute(select(GiftCatalog).where(GiftCatalog.id == gid))
    if res.scalar_one_or_none():
        gid = f"{gid}_{uuid.uuid4().hex[:6]}"

    gift = GiftCatalog(
        id=gid,
        name=payload.name.strip(),
        price=payload.price,
        icon=payload.icon,
        description=payload.description,
        image_url=payload.image_url,
        total_supply=payload.total_supply,
        minted_count=0
    )
    db.add(gift)
    await db.commit()
    return gift.to_dict()


async def _deliver_gift(db, sender_id: str, recipient_id: str, gift_id: str, message: Optional[str], quantity: int = 1):
    if str(recipient_id) == str(sender_id):
        raise HTTPException(status_code=400, detail="Нельзя подарить подарок самому себе")
    quantity = max(1, min(int(quantity or 1), 100))

    gift = (await db.execute(select(GiftCatalog).where(GiftCatalog.id == gift_id))).scalar_one_or_none()
    if not gift:
        raise HTTPException(status_code=404, detail="Подарок не найден")
    if gift.total_supply is not None and (gift.minted_count or 0) + quantity > gift.total_supply:
        raise HTTPException(status_code=400, detail="Подарки этого вида закончились")

    sender = (await db.execute(select(User).where(User.id == str(sender_id)))).scalar_one_or_none()
    recipient = (await db.execute(select(User).where(User.id == str(recipient_id)))).scalar_one_or_none()
    if not recipient:
        raise HTTPException(status_code=404, detail="Получатель не найден")

    total_price = (gift.price or 0) * quantity
    if (sender.balance or 0.0) < total_price:
        raise HTTPException(status_code=400, detail="Недостаточно средств")

    sender.balance = (sender.balance or 0.0) - total_price
    gift.minted_count = (gift.minted_count or 0) + quantity
    entry = {
        "gift_id": gift.id,
        "from_user_id": str(sender.id),
        "message": (message or "").strip()[:500] or None,
        "created_at": datetime.utcnow().isoformat(),
    }
    # JSON-колонку нужно переприсвоить целиком, иначе SQLAlchemy не заметит изменение.
    recipient.gifts = list(recipient.gifts or []) + [entry] * quantity
    await db.commit()

    from app.services.notifications.notification_service import NotificationService

    NotificationService.notify(
        recipient.id,
        "Вам подарок",
        f"{sender.username or 'Пользователь'} подарил(а) вам «{gift.name}»",
        type="gift",
        data={"gift_id": gift.id, "from_user_id": str(sender.id), "url": f"/feed/profile/{recipient.id}"},
    )
    return {"success": True, "message": "Подарок отправлен", "balance": sender.balance}


@gifts_router.post("/send")
async def send_gift(
    payload: GiftSendSchema,
    current_user=Depends(get_current_user),
    db=Depends(get_async_db)
):
    return await _deliver_gift(db, current_user.id, payload.recipient_id, payload.gift_id, payload.message)


class LegacyGiftSendSchema(BaseModel):
    target_user_id: str
    gift_id: str
    quantity: int = 1
    message: Optional[str] = None


@users_gift_router.post("/send-gift")
async def send_gift_legacy(
    payload: LegacyGiftSendSchema,
    current_user=Depends(get_current_user),
    db=Depends(get_async_db)
):
    """Путь, который использует профиль на сайте (/api/v1/users/send-gift)."""
    return await _deliver_gift(
        db, current_user.id, payload.target_user_id, payload.gift_id, payload.message, payload.quantity
    )
