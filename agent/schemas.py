from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class FinalAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str | None
    currency: str | None
    observed_at: str
    source_tool: str
    caveats: list[str] = Field(default_factory=list)
    refused: bool
    refusal_reason: str | None
    assumptions: list[str] = Field(default_factory=list)
    text: str
