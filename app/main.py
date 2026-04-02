"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import engine, Base
from app.routers import health, posts, comments

# Create database tables
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Revuo Demo API",
    description="A demo blog/task API for showcasing AI code review",
    version="0.1.0",
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(health.router)
app.include_router(posts.router, prefix="/api")
app.include_router(comments.router, prefix="/api")
