"""Pydantic request/response models — the API contract."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Role(str, Enum):
    user = "user"
    assistant = "assistant"
    system = "system"


class ChatMessage(BaseModel):
    role: Role
    content: str = Field(min_length=1, max_length=200_000)


class AnalyzeRequest(BaseModel):
    """A detection-engineering analysis request.

    `messages` carries the full conversation so the stateless backend has
    complete context. The latest user turn typically contains a rule to tune.
    """

    messages: list[ChatMessage] = Field(min_length=1)
    stream: bool = True
    # Optional override; falls back to configured default when omitted.
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)

    def last_user_content(self) -> str:
        for msg in reversed(self.messages):
            if msg.role == Role.user:
                return msg.content
        return ""


class StreamDelta(BaseModel):
    """A single Server-Sent Event payload during streaming."""

    type: Literal["meta", "token", "done", "error"]
    content: str = ""


class HealthResponse(BaseModel):
    status: Literal["healthy", "degraded"]
    model: str
    configured: bool
    version: str


class LLMHealthResponse(BaseModel):
    """Readiness of the self-hosted DeepSeek-R1 (Ollama) engine."""

    provider: str
    model: str
    status: Literal["healthy", "unhealthy"]
    base_url: str
    detail: str = ""


class PromptTemplate(BaseModel):
    id: str
    title: str
    description: str
    prompt: str
    category: str


class DetectionRule(BaseModel):
    id: str
    name: str
    platform: str
    query: str
    mitre: list[str]
    description: str
