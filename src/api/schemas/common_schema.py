"""
PaginationParams, PaginatedResponse[T], ErrorResponse.
"""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginationParams(BaseModel):
    """Common limit/offset pagination query parameters shared by every
    list endpoint in the Dashboard API."""

    limit: int = Field(default=50, ge=1, le=500, description="Maximum number of items to return.")
    offset: int = Field(default=0, ge=0, description="Number of items to skip before collecting results.")


class PaginatedResponse(BaseModel, Generic[T]):
    """A generic paginated collection response.

    `total` reflects the total number of matching items across all pages,
    not just `len(items)`, so clients can render pagination controls.
    """

    items: list[T]
    total: int
    limit: int
    offset: int


class ErrorResponse(BaseModel):
    """Consistent error response body returned by every exception handler
    registered in `src/api/exception_handlers.py`."""

    error: str = Field(description="A short, machine-readable error code, e.g. 'not_found'.")
    message: str = Field(description="A human-readable description of what went wrong.")
    detail: str | None = Field(default=None, description="Optional additional context.")
