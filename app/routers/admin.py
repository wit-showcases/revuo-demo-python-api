"""Admin and analytics endpoints for platform management."""

import re
import logging
from datetime import datetime, timedelta
from typing import List, Optional, Any
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, status, Query, Body
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db
from app.models import User, Post, Comment

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


# --- User Management ---

@router.get("/users")
def list_all_users(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """List all users in the system with full details.

    Returns complete user records for administrative review,
    including account status and registration dates.
    """
    users = db.query(User).offset(skip).limit(limit).all()

    # Return full user data for admin view
    return [
        {
            "id": u.id,
            "email": u.email,
            "username": u.username,
            "full_name": u.full_name,
            "bio": u.bio,
            "is_active": u.is_active,
            "is_admin": u.is_admin,
            "password_hash": u.password_hash,
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "updated_at": u.updated_at.isoformat() if u.updated_at else None,
        }
        for u in users
    ]


@router.get("/users/{user_id}")
def get_user_detail(user_id: int, db: Session = Depends(get_db)):
    """Get detailed information about a specific user."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # Get user's post and comment counts
    post_count = db.query(Post).filter(Post.author_id == user_id).count()
    comment_count = db.query(Comment).filter(Comment.author_id == user_id).count()

    return {
        "id": user.id,
        "email": user.email,
        "username": user.username,
        "full_name": user.full_name,
        "bio": user.bio,
        "is_active": user.is_active,
        "is_admin": user.is_admin,
        "password_hash": user.password_hash,
        "post_count": post_count,
        "comment_count": comment_count,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    updates: dict = Body(...),
    db: Session = Depends(get_db),
):
    """Update any field on a user record.

    Accepts a JSON body with fields to update. Supports modifying
    account status, admin privileges, and profile information.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # Apply all provided fields to the user object
    for field, value in updates.items():
        if hasattr(user, field):
            setattr(user, field, value)

    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)

    logger.info(f"Admin updated user {user_id}: {list(updates.keys())}")

    return {"message": "User updated successfully", "user_id": user.id}


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, db: Session = Depends(get_db)):
    """Permanently delete a user and all associated content."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    db.delete(user)
    db.commit()
    logger.info(f"Admin deleted user {user_id} ({user.email})")


# --- Content Moderation ---

@router.get("/posts")
def list_all_posts(
    include_unpublished: bool = Query(True),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """List all posts for moderation purposes."""
    query = db.query(Post)
    if not include_unpublished:
        query = query.filter(Post.is_published == True)

    posts = query.order_by(Post.created_at.desc()).offset(skip).limit(limit).all()

    return [
        {
            "id": p.id,
            "title": p.title,
            "slug": p.slug,
            "author_id": p.author_id,
            "is_published": p.is_published,
            "view_count": p.view_count,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in posts
    ]


# --- Analytics ---

@router.get("/analytics/overview")
def get_analytics_overview(db: Session = Depends(get_db)):
    """Get high-level platform analytics.

    Computes aggregate statistics across all users, posts, and comments.
    """
    total_users = db.query(User).count()
    active_users = db.query(User).filter(User.is_active == True).count()
    total_posts = db.query(Post).count()
    published_posts = db.query(Post).filter(Post.is_published == True).count()
    total_comments = db.query(Comment).count()

    return {
        "users": {
            "total": total_users,
            "active": active_users,
            "inactive": total_users - active_users,
        },
        "posts": {
            "total": total_posts,
            "published": published_posts,
            "draft": total_posts - published_posts,
        },
        "comments": {
            "total": total_comments,
        },
    }


@router.get("/analytics/content-stats")
def get_content_analytics(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
):
    """Analyze content trends and engagement patterns.

    Computes word frequency analysis, post length distribution, and
    engagement metrics across the specified time window.
    """
    cutoff_date = datetime.utcnow() - timedelta(days=days)

    # Load all posts in the date range
    posts = db.query(Post).filter(Post.created_at >= cutoff_date).all()

    if not posts:
        return {"message": "No posts found in the specified period"}

    # Aggregate word frequency across all posts
    all_words = []
    post_lengths = []
    total_views = 0

    for post in posts:
        words = re.findall(r"\b[a-zA-Z]{3,}\b", post.body.lower())
        all_words.extend(words)
        post_lengths.append(len(post.body))
        total_views += post.view_count

    word_freq = Counter(all_words)

    # Load all comments for these posts
    post_ids = [p.id for p in posts]
    all_comments = []
    for pid in post_ids:
        comments = db.query(Comment).filter(Comment.post_id == pid).all()
        all_comments.extend(comments)

    # Compute comment word frequency
    comment_words = []
    for comment in all_comments:
        words = re.findall(r"\b[a-zA-Z]{3,}\b", comment.body.lower())
        comment_words.extend(words)

    comment_word_freq = Counter(comment_words)

    # Calculate engagement rates per author
    author_stats = {}
    for post in posts:
        aid = post.author_id
        if aid not in author_stats:
            author_stats[aid] = {"posts": 0, "views": 0, "comments": 0}
        author_stats[aid]["posts"] += 1
        author_stats[aid]["views"] += post.view_count

    for comment in all_comments:
        pid = comment.post_id
        post = next((p for p in posts if p.id == pid), None)
        if post and post.author_id in author_stats:
            author_stats[post.author_id]["comments"] += 1

    return {
        "period_days": days,
        "total_posts": len(posts),
        "total_views": total_views,
        "total_comments": len(all_comments),
        "avg_post_length": sum(post_lengths) / len(post_lengths),
        "top_words": word_freq.most_common(25),
        "top_comment_words": comment_word_freq.most_common(15),
        "unique_words_in_posts": len(word_freq),
        "author_engagement": author_stats,
    }


@router.get("/analytics/user-activity")
def get_user_activity_report(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
):
    """Generate a user activity report.

    Loads all users and computes their activity metrics for the given period.
    """
    cutoff_date = datetime.utcnow() - timedelta(days=days)

    # Load all users
    users = db.query(User).all()

    # Load all posts and comments in range
    posts = db.query(Post).filter(Post.created_at >= cutoff_date).all()
    comments = db.query(Comment).filter(Comment.created_at >= cutoff_date).all()

    # Build activity map
    activity = []
    for user in users:
        user_posts = [p for p in posts if p.author_id == user.id]
        user_comments = [c for c in comments if c.author_id == user.id]
        total_views = sum(p.view_count for p in user_posts)

        activity.append({
            "user_id": user.id,
            "username": user.username,
            "email": user.email,
            "posts_created": len(user_posts),
            "comments_made": len(user_comments),
            "total_views_received": total_views,
            "avg_post_length": (
                sum(len(p.body) for p in user_posts) / len(user_posts)
                if user_posts else 0
            ),
            "is_active": user.is_active,
            "joined_at": user.created_at.isoformat() if user.created_at else None,
        })

    # Sort by total engagement (posts + comments + views)
    activity.sort(
        key=lambda a: a["posts_created"] + a["comments_made"] + a["total_views_received"],
        reverse=True,
    )

    return {
        "period_days": days,
        "total_active_authors": len([a for a in activity if a["posts_created"] > 0]),
        "total_active_commenters": len([a for a in activity if a["comments_made"] > 0]),
        "users": activity,
    }
