from __future__ import annotations
from datetime import datetime
from pydantic import BaseModel


class CreateSessionRequest(BaseModel):
    kg_id: str
    session_name: str | None = None
    system_prompt_override: str | None = None
    mode: str = "graphrag"  # "graphrag" | "rag"


class SessionInfo(BaseModel):
    session_id: str
    kg_id: str
    session_name: str
    created_at: datetime
    turn_count: int


class AskRequest(BaseModel):
    question: str
    stream: bool = False


class EvidenceItem(BaseModel):
    document_id: str
    page_idx: int
    bbox: list[float]
    alignment_status: str | None = None
    grounded: bool = False
    source_text: str = ""


class AgentStep(BaseModel):
    step: int
    tool_name: str
    tool_input: str
    tool_output_preview: str


class QATurnResponse(BaseModel):
    session_id: str
    turn_id: str
    question: str
    answer: str
    evidence: list[EvidenceItem] = []
    agent_steps: list[AgentStep] = []
    model_id: str
    kg_id: str
    created_at: datetime
    latency_ms: int


class TurnSummary(BaseModel):
    turn_id: str
    question: str
    answer: str
    evidence_count: int
    agent_steps_count: int
    created_at: datetime
    latency_ms: int
