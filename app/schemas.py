"""Pydantic schemas for request/response validation."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr


# --- User Schemas ---

class UserBase(BaseModel):
    email: str
    username: str
    full_name: Optional[str] = None


class UserCreate(UserBase):
    password: str


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    bio: Optional[str] = None


class UserResponse(BaseModel):
    id: int
    email: str
    username: str
    full_name: Optional[str] = None
    bio: Optional[str] = None
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# --- Post Schemas ---

class PostBase(BaseModel):
    title: str
    body: str


class PostCreate(PostBase):
    is_published: bool = False


class PostUpdate(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    is_published: Optional[bool] = None


class PostResponse(BaseModel):
    id: int
    title: str
    body: str
    slug: str
    is_published: bool
    view_count: int
    author_id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# --- Comment Schemas ---

class CommentBase(BaseModel):
    body: str


class CommentCreate(CommentBase):
    pass


class CommentResponse(BaseModel):
    id: int
    body: str
    author_id: int
    post_id: int
    created_at: datetime

    class Config:
        from_attributes = True


# --- Auth Schemas ---

class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
