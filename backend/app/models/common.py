from __future__ import annotations
import uuid
from typing import Any, Generic, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")


def new_trace_id() -> str:
    return str(uuid.uuid4())


class ApiResponse(BaseModel, Generic[T]):
    code: int = 0
    msg: str = "ok"
    data: T | None = None
    trace_id: str = Field(default_factory=new_trace_id)

    @classmethod
    def ok(cls, data: Any = None, msg: str = "ok") -> "ApiResponse":
        return cls(code=0, msg=msg, data=data)

    @classmethod
    def err(cls, code: int, msg: str) -> "ApiResponse":
        return cls(code=code, msg=msg, data=None)


class PagedData(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
