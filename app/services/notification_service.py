import uuid
from typing import List
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system import Notification, NotificationType


async def create_notification_record(
    db: AsyncSession,
    user_id: uuid.UUID,
    title: str,
    message: str,
    notification_type: NotificationType = NotificationType.INFO,
) -> Notification:
    """Create a new user notification."""
    notification = Notification(
        user_id=user_id,
        title=title,
        message=message,
        type=notification_type,
        is_read=False,
    )
    db.add(notification)
    await db.flush()  # Gets notification.id
    return notification


async def list_user_notifications(
    db: AsyncSession, user_id: uuid.UUID, unread_only: bool = False
) -> List[Notification]:
    """Retrieve notifications list for a specific user ID."""
    query = select(Notification).filter(Notification.user_id == user_id)
    if unread_only:
        query = query.filter(Notification.is_read == False)
    query = query.order_by(Notification.created_at.desc())

    result = await db.execute(query)
    return list(result.scalars().all())


async def mark_notification_as_read(
    db: AsyncSession, user_id: uuid.UUID, notification_id: uuid.UUID
) -> Notification:
    """Mark a specific notification as read, checking owner matches user ID."""
    from app.core.exceptions import RecordNotFoundException
    query = select(Notification).filter(
        Notification.id == notification_id, Notification.user_id == user_id
    )
    result = await db.execute(query)
    notification = result.scalars().first()
    if not notification:
        raise RecordNotFoundException("Notification not found")

    notification.is_read = True
    db.add(notification)
    await db.commit()
    await db.refresh(notification)
    return notification
