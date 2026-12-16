"""Bounded, run-local knowledge inputs for agentic retrieval."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RagDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    text: str = Field(min_length=1, max_length=6000)


class RagConfig(BaseModel):
    """Immutable input snapshot; no shared corpus or external I/O is implied."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    documents: tuple[RagDocument, ...] = Field(min_length=1, max_length=12)
    top_k: int = Field(default=3, ge=1, le=3)
    max_rounds: int = Field(default=3, ge=1, le=4)

    @model_validator(mode="after")
    def validate_corpus(self) -> RagConfig:
        if len({document.id for document in self.documents}) != len(self.documents):
            raise ValueError("RAG document IDs must be unique within a run")
        if any(not document.text.strip() for document in self.documents):
            raise ValueError("RAG documents must contain non-whitespace text")
        if sum(len(document.text.encode("utf-8")) for document in self.documents) > 24000:
            raise ValueError("RAG corpus exceeds the 24,000 UTF-8 byte limit")
        return self


class CitedClaim(BaseModel):
    """Structured output required from an optional trusted generation adapter."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1, max_length=1000)
    citations: tuple[str, ...] = Field(min_length=1, max_length=12)


class RagGenerator(Protocol):
    """An injected model adapter; source excerpts must be treated as untrusted data."""

    def __call__(
        self, objective: str, evidence: tuple[dict, ...],
    ) -> list[CitedClaim]: ...
