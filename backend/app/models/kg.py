from __future__ import annotations
from datetime import datetime
from pydantic import BaseModel


class ProvenanceItem(BaseModel):
    document_id: str
    page_idx: int
    bbox: list[float]
    alignment_status: str | None = None
    grounded: bool = False
    extraction_index: int | None = None
    char_interval: dict | None = None


class KGNode(BaseModel):
    node_id: str
    label: str
    entity_type: str
    occurrence_count: int = 1
    provenance: list[ProvenanceItem] = []
    attributes: dict[str, str] = {}


class KGEdge(BaseModel):
    edge_id: str
    source_node_id: str
    source_label: str
    relation: str
    target_node_id: str
    target_label: str
    provenance: list[ProvenanceItem] = []


class KGSummary(BaseModel):
    kg_id: str
    kg_name: str
    source_file_id: str | None = None
    source_filename: str | None = None
    node_count: int
    edge_count: int
    document_count: int
    entity_type_distribution: dict[str, int]
    relation_types: list[str]
    grounded_percent: float
    created_at: datetime


class KGListItem(BaseModel):
    kg_id: str
    kg_name: str
    source_file_id: str | None = None
    source_filename: str | None = None
    node_count: int
    edge_count: int
    entity_types: dict[str, int]
    relation_types: list[str]
    grounded_percent: float
    created_at: datetime


class EntitySearchResult(BaseModel):
    node_id: str
    label: str
    entity_type: str
    occurrence_count: int
    match_score: int


class EntityRelationsResponse(BaseModel):
    node_id: str
    label: str
    out_edges: list[dict]
    in_edges: list[dict]
    out_edge_count: int
    in_edge_count: int


class PathHop(BaseModel):
    from_node_id: str
    from_label: str
    relation: str
    to_node_id: str
    to_label: str


class PathResponse(BaseModel):
    from_node_id: str
    to_node_id: str
    path_length: int | None
    hops: list[PathHop]
    message: str | None = None


class SourceResponse(BaseModel):
    kg_id: str
    document_id: str
    page_idx: int
    text: str
