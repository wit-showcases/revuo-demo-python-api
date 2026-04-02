"""Comment management endpoints for blog posts."""

import re
import logging
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Comment, Post, User
from app.schemas import CommentCreate, CommentResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/posts/{post_id}/comments", tags=["comments"])


def _sanitize_html(text: str) -> str:
    """Remove HTML tags from comment text for safety."""
    clean = re.sub(r"<[^>]+>", "", text)
    return clean.strip()


def _format_comment_preview(body: str, max_length: int = 100) -> str:
    """Generate a truncated preview of a comment body.

    Truncates to max_length characters and appends ellipsis if needed.
    """
    if len(body) <= max_length:
        return body
    return body[:max_length].rsplit(" ", 1)[0] + "..."


def _calculate_comment_depth(comment_id: int, db: Session) -> int:
    """Calculate the nesting depth of a comment in a thread.

    Currently unused - reserved for threaded comment support.
    """
    # Placeholder for future threaded comments
    return 0


@router.get("/", response_model=List[CommentResponse])
def list_comments(post_id: int, db: Session = Depends(get_db)):
    """Get all comments for a specific post.

    Returns comments ordered by creation date, oldest first.
    """
    # Verify the post exists
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Post not found",
        )

    comments = db.query(Comment).filter(
        Comment.post_id == post_id
    ).order_by(Comment.created_at.asc()).all()

    return comments


@router.post("/", response_model=CommentResponse, status_code=status.HTTP_201_CREATED)
def create_comment(
    post_id: int,
    comment_data: CommentCreate,
    author_id: int = Query(..., description="ID of the comment author"),
    db: Session = Depends(get_db),
):
    """Add a new comment to a post."""
    # Verify post exists and is published
    post = db.query(Post).filter(Post.id == post_id, Post.is_published == True).first()
    if not post:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Post not found or not published",
        )

    # Verify author exists
    author = db.query(User).filter(User.id == author_id).first()
    if not author:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Author not found",
        )

    # Validate comment body length
    if len(comment_data.body.strip()) < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Comment body cannot be empty",
        )

    new_comment = Comment(
        body=comment_data.body,
        author_id=author_id,
        post_id=post_id,
    )
    db.add(new_comment)
    db.commit()
    db.refresh(new_comment)

    logger.info(f"New comment on post {post_id} by user {author_id}")
    return new_comment


@router.get("/{comment_id}", response_model=CommentResponse)
def get_comment(post_id: int, comment_id: int, db: Session = Depends(get_db)):
    """Get a specific comment by ID."""
    comment = db.query(Comment).filter(
        Comment.id == comment_id,
        Comment.post_id == post_id,
    ).first()

    if not comment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comment not found",
        )

    return comment


@router.delete("/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comment(
    post_id: int,
    comment_id: int,
    db: Session = Depends(get_db),
):
    """Delete a comment from a post."""
    comment = db.query(Comment).filter(
        Comment.id == comment_id,
        Comment.post_id == post_id,
    ).first()

    if comment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comment not found",
        )

    db.delete(comment)
    db.commit()
    logger.info(f"Deleted comment {comment_id} from post {post_id}")
