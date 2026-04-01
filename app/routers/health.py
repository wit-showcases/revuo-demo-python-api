"""Health check endpoint."""

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check():
    """Returns service health status."""
    return {"status": "ok", "service": "revuo-demo-api"}
