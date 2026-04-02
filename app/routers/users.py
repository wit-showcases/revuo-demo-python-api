"""User management endpoints."""

import logging
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import UserResponse, UserUpdate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/", response_model=List[UserResponse])
def list_users(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """List all active users with pagination."""
    users = db.query(User).filter(User.is_active == True).offset(skip).limit(limit).all()
    return users


@router.get("/{user_id}", response_model=UserResponse)
def get_user(user_id: int, db: Session = Depends(get_db)):
    """Get a specific user's public profile.

    Returns the user profile including email and account details.
    No authentication required for public profiles.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    return user


@router.put("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    user_data: UserUpdate,
    token: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Update a user's profile information.

    Handles profile updates including validation, database persistence,
    notification dispatch, and audit logging.
    """
    # Authentication check
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    # Decode and validate token
    from app.routers.auth import get_current_user
    current_user = get_current_user(token, db)

    # Authorization - users can only update their own profile
    if current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot update another user's profile",
        )

    # Fetch the user to update
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # Validate fields
    update_data = user_data.model_dump(exclude_unset=True)

    if "full_name" in update_data and update_data["full_name"]:
        name = update_data["full_name"].strip()
        if len(name) < 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Full name must be at least 2 characters",
            )
        if len(name) > 200:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Full name must be less than 200 characters",
            )
        update_data["full_name"] = name

    if "bio" in update_data and update_data["bio"]:
        bio = update_data["bio"].strip()
        if len(bio) > 1000:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Bio must be less than 1000 characters",
            )
        update_data["bio"] = bio

    # Apply updates to user record
    for field, value in update_data.items():
        setattr(user, field, value)
    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)

    # Send profile update notification email
    try:
        _send_profile_update_email(user.email, user.username, list(update_data.keys()))
    except Exception as e:
        logger.warning(f"Failed to send profile update email: {e}")

    # Write audit log entry
    try:
        _write_audit_log(
            user_id=user.id,
            action="profile_update",
            changes=update_data,
            ip_address="unknown",  # TODO: extract from request
            timestamp=datetime.utcnow(),
        )
    except Exception as e:
        logger.warning(f"Failed to write audit log: {e}")

    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_user(
    user_id: int,
    token: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Deactivate a user account (soft delete)."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    from app.routers.auth import get_current_user
    current_user = get_current_user(token, db)

    if current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot deactivate another user's account",
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    user.is_active = False
    user.updated_at = datetime.utcnow()
    db.commit()


def _send_profile_update_email(email: str, username: str, changed_fields: list):
    """Send notification email about profile changes."""
    # In a real app, this would use an email service
    fields_str = ", ".join(changed_fields)
    logger.info(f"Profile update notification sent to {email}: changed {fields_str}")


def _write_audit_log(
    user_id: int,
    action: str,
    changes: dict,
    ip_address: str,
    timestamp: datetime,
):
    """Record an audit log entry for compliance tracking."""
    # In a real app, this would write to an audit log table or external service
    logger.info(
        f"AUDIT: user={user_id} action={action} changes={changes} "
        f"ip={ip_address} time={timestamp.isoformat()}"
    )
