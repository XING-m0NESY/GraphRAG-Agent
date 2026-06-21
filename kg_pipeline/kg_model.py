"""Graph data model and pluggable export backends for kg_pipeline.

Defines a backend-agnostic in-memory representation of the knowledge graph
(`NodeRecord` / `EdgeRecord`, accumulated and deduplicated by `GraphBackend`),
plus a concrete `NetworkXBackend` that exports to GraphML + JSON (no external
database required -- matches the "MVP doesn't depend on an external DB"
principle stated in both docs/mineru-api-spec_v1.0.md and
docs/langextract-spec-v1.0.md).

Adding a new backend later (e.g. Neo4j) means subclassing `GraphBackend` and
overriding only `save()` -- the node/edge accumulation and merge/dedup logic
in the base class is reused as-is, so entity/relationship resolution code in
kg_builder.py never needs to change.
"""

from __future__ import annotations

import abc
import dataclasses
import json
import pathlib
from typing import Any

import networkx as nx


@dataclasses.dataclass
class ProvenanceEntry:
  """One occurrence of an entity/relationship, traced back to its source.

  `document_id`/`page_idx` identify which MinerU page the occurrence came
  from; `char_interval` is the offset within that page's text as returned
  by LangExtract; `bbox` is resolved by mineru_adapter's offset map back to
  the original MinerU content_list.json element's bounding box.
  """

  document_id: str
  page_idx: int | None
  char_interval: tuple[int | None, int | None] | None
  bbox: list[float] | None
  alignment_status: str | None
  grounded: bool

  def to_dict(self) -> dict[str, Any]:
    return dataclasses.asdict(self)


@dataclasses.dataclass
class NodeRecord:
  """A graph node (entity), possibly merged from multiple occurrences."""

  node_id: str
  label: str
  node_type: str  # the LangExtract extraction_class, e.g. "entity"
  attributes: dict[str, Any] = dataclasses.field(default_factory=dict)
  provisional: bool = False  # True if only ever created from a dangling head/tail
  provenance: list[ProvenanceEntry] = dataclasses.field(default_factory=list)

  def merge(self, other: NodeRecord) -> None:
    """Merges another occurrence of the "same" node into this one."""
    for key, value in other.attributes.items():
      if value and not self.attributes.get(key):
        self.attributes[key] = value
    if self.provisional and not other.provisional:
      self.provisional = False
    self.provenance.extend(other.provenance)

  def to_dict(self) -> dict[str, Any]:
    return {
        "node_id": self.node_id,
        "label": self.label,
        "node_type": self.node_type,
        "attributes": self.attributes,
        "provisional": self.provisional,
        "grounded": any(p.grounded for p in self.provenance),
        "occurrence_count": len(self.provenance),
        "provenance": [p.to_dict() for p in self.provenance],
    }


@dataclasses.dataclass
class EdgeRecord:
  """A graph edge (relationship) between two node ids."""

  src_id: str
  dst_id: str
  relation: str
  attributes: dict[str, Any] = dataclasses.field(default_factory=dict)
  provenance: list[ProvenanceEntry] = dataclasses.field(default_factory=list)

  @property
  def key(self) -> tuple[str, str, str]:
    return (self.src_id, self.dst_id, self.relation)

  def merge(self, other: EdgeRecord) -> None:
    for key, value in other.attributes.items():
      if value and not self.attributes.get(key):
        self.attributes[key] = value
    self.provenance.extend(other.provenance)

  def to_dict(self) -> dict[str, Any]:
    return {
        "src_id": self.src_id,
        "dst_id": self.dst_id,
        "relation": self.relation,
        "attributes": self.attributes,
        "grounded": any(p.grounded for p in self.provenance),
        "occurrence_count": len(self.provenance),
        "provenance": [p.to_dict() for p in self.provenance],
    }


def normalize_node_id(text: str) -> str:
  """Canonicalizes entity text into a node-id for dedup/merge matching.

  MVP-level normalization only (strip + lowercase + whitespace collapse) --
  no semantic entity resolution (aliases/synonyms), per the plan's stated
  scope limits.
  """
  return " ".join(text.strip().lower().split())


class GraphBackend(abc.ABC):
  """Backend-agnostic node/edge accumulation, with pluggable export.

  Subclasses only need to implement `save()`; node/edge dedup and merge
  semantics live here so every backend behaves identically in that regard.
  """

  def __init__(self) -> None:
    self._nodes: dict[str, NodeRecord] = {}
    self._edges: dict[tuple[str, str, str], EdgeRecord] = {}

  def add_node(self, record: NodeRecord) -> None:
    existing = self._nodes.get(record.node_id)
    if existing is None:
      self._nodes[record.node_id] = record
    else:
      existing.merge(record)

  def add_edge(self, record: EdgeRecord) -> None:
    existing = self._edges.get(record.key)
    if existing is None:
      self._edges[record.key] = record
    else:
      existing.merge(record)

  def get_node(self, node_id: str) -> NodeRecord | None:
    return self._nodes.get(node_id)

  @property
  def nodes(self) -> list[NodeRecord]:
    return list(self._nodes.values())

  @property
  def edges(self) -> list[EdgeRecord]:
    return list(self._edges.values())

  @abc.abstractmethod
  def save(self, output_dir: pathlib.Path) -> None:
    """Persists the accumulated graph to `output_dir`."""


class NetworkXBackend(GraphBackend):
  """Default MVP backend: in-memory networkx graph, exported to files.

  Produces `graph.graphml` (importable into Neo4j/Gephi/yEd) plus
  human-readable `nodes.json`/`edges.json` carrying the full structured
  attributes/provenance (GraphML attribute values must be scalar, so the
  graphml export JSON-encodes `attributes`/`provenance` into string fields;
  the JSON files keep them as native nested structures).
  """

  def save(self, output_dir: pathlib.Path) -> None:
    output_dir = pathlib.Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    graph = nx.MultiDiGraph()
    for node in self.nodes:
      graph.add_node(
          node.node_id,
          label=node.label,
          node_type=node.node_type,
          provisional=node.provisional,
          grounded=any(p.grounded for p in node.provenance),
          occurrence_count=len(node.provenance),
          attributes_json=json.dumps(node.attributes, ensure_ascii=False),
          provenance_json=json.dumps(
              [p.to_dict() for p in node.provenance], ensure_ascii=False
          ),
      )
    for edge in self.edges:
      graph.add_edge(
          edge.src_id,
          edge.dst_id,
          relation=edge.relation,
          grounded=any(p.grounded for p in edge.provenance),
          occurrence_count=len(edge.provenance),
          attributes_json=json.dumps(edge.attributes, ensure_ascii=False),
          provenance_json=json.dumps(
              [p.to_dict() for p in edge.provenance], ensure_ascii=False
          ),
      )

    nx.write_graphml(graph, output_dir / "graph.graphml")

    (output_dir / "nodes.json").write_text(
        json.dumps(
            [n.to_dict() for n in self.nodes], ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
    (output_dir / "edges.json").write_text(
        json.dumps(
            [e.to_dict() for e in self.edges], ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
