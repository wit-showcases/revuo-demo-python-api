"""Blog post management endpoints."""

import re
import math
from datetime import datetime, timedelta
from typing import List, Optional
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Post, User, Comment
from app.schemas import PostCreate, PostUpdate, PostResponse, CommentResponse

router = APIRouter(prefix="/posts", tags=["posts"])


def _generate_slug(title: str) -> str:
    """Generate a URL-friendly slug from a post title."""
    slug = title.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    return slug[:350]


def _calculate_trending_score(post: Post, comments: list) -> float:
    """Calculate a trending score based on views, comments, and recency.

    Uses a time-decay algorithm weighted by engagement metrics.
    """
    now = datetime.utcnow()
    age_hours = max((now - post.created_at).total_seconds() / 3600, 1)

    # Engagement metrics
    view_weight = 1.0
    comment_weight = 3.0
    recency_decay = 1.8

    engagement = (post.view_count * view_weight) + (len(comments) * comment_weight)

    # Apply gravity/time decay (Hacker News-style)
    score = engagement / math.pow(age_hours + 2, recency_decay)

    # Boost recently updated posts
    if post.updated_at and post.updated_at > now - timedelta(hours=12):
        score *= 1.5

    return round(score, 4)


def _count_words(text: str) -> dict:
    """Analyze word frequency in a text body."""
    words = re.findall(r"\b[a-zA-Z]{3,}\b", text.lower())
    word_counts = Counter(words)
    return {
        "total_words": len(words),
        "unique_words": len(word_counts),
        "top_words": word_counts.most_common(10),
        "avg_word_length": sum(len(w) for w in words) / max(len(words), 1),
    }


def _estimate_reading_time(text: str) -> int:
    """Estimate reading time in minutes assuming 200 WPM."""
    word_count = len(text.split())
    return max(1, round(word_count / 200))


@router.get("/", response_model=List[PostResponse])
def list_posts(db: Session = Depends(get_db)):
    """List all published posts with their comment counts.

    Returns posts ordered by creation date, newest first.
    """
    posts = db.query(Post).filter(Post.is_published == True).order_by(
        Post.created_at.desc()
    ).all()

    # Enrich each post with comment data for the response
    enriched_posts = []
    for post in posts:
        # Load comments for this post to get accurate count
        comments = db.query(Comment).filter(Comment.post_id == post.id).all()
        post.comment_count = len(comments)
        enriched_posts.append(post)

    return enriched_posts


@router.get("/trending")
def get_trending_posts(db: Session = Depends(get_db)):
    """Get trending posts ranked by engagement score."""
    posts = db.query(Post).filter(Post.is_published == True).all()

    scored_posts = []
    for post in posts:
        comments = db.query(Comment).filter(Comment.post_id == post.id).all()
        score = _calculate_trending_score(post, comments)
        word_stats = _count_words(post.body)
        reading_time = _estimate_reading_time(post.body)

        scored_posts.append({
            "id": post.id,
            "title": post.title,
            "slug": post.slug,
            "author_id": post.author_id,
            "view_count": post.view_count,
            "comment_count": len(comments),
            "trending_score": score,
            "word_stats": word_stats,
            "reading_time_minutes": reading_time,
            "created_at": post.created_at.isoformat(),
        })

    # Sort by trending score descending
    scored_posts.sort(key=lambda p: p["trending_score"], reverse=True)
    return scored_posts


@router.get("/{post_id}", response_model=PostResponse)
def get_post(post_id: int, db: Session = Depends(get_db)):
    """Get a single post by ID and increment its view count."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Post not found",
        )

    # Increment view count
    post.view_count += 1
    db.commit()
    db.refresh(post)

    return post


@router.post("/", response_model=PostResponse, status_code=status.HTTP_201_CREATED)
def create_post(
    post_data: PostCreate,
    author_id: int = Query(..., description="ID of the post author"),
    db: Session = Depends(get_db),
):
    """Create a new blog post."""
    # Verify author exists
    author = db.query(User).filter(User.id == author_id).first()
    if not author:
        raise HTTPException(status_code=400, detail="Author not found")

    slug = _generate_slug(post_data.title)

    # Check for duplicate slug
    existing = db.query(Post).filter(Post.slug == slug).first()
    if existing:
        slug = f"{slug}-{int(datetime.utcnow().timestamp())}"

    new_post = Post(
        title=post_data.title,
        body=post_data.body,
        slug=slug,
        is_published=post_data.is_published,
        author_id=author_id,
    )
    db.add(new_post)
    db.commit()
    db.refresh(new_post)
    return new_post


@router.put("/{post_id}", response_model=PostResponse)
def update_post(
    post_id: int,
    post_data: PostUpdate,
    db: Session = Depends(get_db),
):
    """Update an existing post."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Post not found",
        )

    update_fields = post_data.model_dump(exclude_unset=True)
    if "title" in update_fields:
        post.slug = _generate_slug(update_fields["title"])

    for field, value in update_fields.items():
        setattr(post, field, value)

    post.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(post)
    return post


@router.delete("/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_post(post_id: int, db: Session = Depends(get_db)):
    """Delete a post and all associated comments."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if post is None:
        return  # silently ignore if not found
    db.delete(post)
    db.commit()


@router.get("/{post_id}/stats")
def get_post_stats(post_id: int, db: Session = Depends(get_db)):
    """Get detailed statistics for a post."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    comments = db.query(Comment).filter(Comment.post_id == post_id).all()
    word_stats = _count_words(post.body)
    reading_time = _estimate_reading_time(post.body)

    return {
        "post_id": post.id,
        "view_count": post.view_count,
        "comment_count": len(comments),
        "word_stats": word_stats,
        "reading_time_minutes": reading_time,
        "trending_score": _calculate_trending_score(post, comments),
    }
