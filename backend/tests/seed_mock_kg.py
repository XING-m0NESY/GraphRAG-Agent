"""Create a mock KG in the output directory for testing KG and QA endpoints."""
import json
import sys
from pathlib import Path
from datetime import datetime, timezone

BASE_DIR = Path(__file__).resolve().parent.parent

OUTPUT_DIR = BASE_DIR / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

KG_ID = "kg_test_mock_001"
KG_DIR = OUTPUT_DIR / KG_ID
KG_DIR.mkdir(exist_ok=True)

NODES = [
    {
        "node_id": "openai",
        "label": "OpenAI",
        "entity_type": "Organization",
        "occurrence_count": 2,
        "provenance": [
            {"document_id": "page_0000", "page_idx": 0, "bbox": [111, 170, 723, 209],
             "alignment_status": "match_exact", "grounded": True}
        ],
        "attributes": {"entity_type": "Organization"},
    },
    {
        "node_id": "anthropic",
        "label": "Anthropic",
        "entity_type": "Organization",
        "occurrence_count": 1,
        "provenance": [
            {"document_id": "page_0000", "page_idx": 0, "bbox": [111, 210, 723, 250],
             "alignment_status": "match_exact", "grounded": True}
        ],
        "attributes": {"entity_type": "Organization"},
    },
    {
        "node_id": "sam_altman",
        "label": "Sam Altman",
        "entity_type": "Person",
        "occurrence_count": 1,
        "provenance": [
            {"document_id": "page_0000", "page_idx": 0, "bbox": [111, 251, 400, 280],
             "alignment_status": "match_exact", "grounded": True}
        ],
        "attributes": {"entity_type": "Person"},
    },
    {
        "node_id": "dario_amodei",
        "label": "Dario Amodei",
        "entity_type": "Person",
        "occurrence_count": 1,
        "provenance": [
            {"document_id": "page_0000", "page_idx": 0, "bbox": [111, 281, 400, 310],
             "alignment_status": "match_exact", "grounded": True}
        ],
        "attributes": {"entity_type": "Person"},
    },
    {
        "node_id": "san_francisco",
        "label": "San Francisco",
        "entity_type": "Location",
        "occurrence_count": 1,
        "provenance": [
            {"document_id": "page_0000", "page_idx": 0, "bbox": [111, 311, 400, 340],
             "alignment_status": "match_exact", "grounded": True}
        ],
        "attributes": {"entity_type": "Location"},
    },
]

EDGES = [
    {
        "edge_id": "openai__签署协议__anthropic__0",
        "source_node_id": "openai",
        "source_label": "OpenAI",
        "relation": "签署协议",
        "target_node_id": "anthropic",
        "target_label": "Anthropic",
        "provenance": [
            {"document_id": "page_0000", "page_idx": 0, "bbox": [111, 170, 723, 209],
             "alignment_status": "match_exact", "grounded": True}
        ],
    },
    {
        "edge_id": "sam_altman__任职于__openai__1",
        "source_node_id": "sam_altman",
        "source_label": "Sam Altman",
        "relation": "任职于",
        "target_node_id": "openai",
        "target_label": "OpenAI",
        "provenance": [
            {"document_id": "page_0000", "page_idx": 0, "bbox": [111, 251, 400, 280],
             "alignment_status": "match_exact", "grounded": True}
        ],
    },
    {
        "edge_id": "dario_amodei__创立__anthropic__2",
        "source_node_id": "dario_amodei",
        "source_label": "Dario Amodei",
        "relation": "创立",
        "target_node_id": "anthropic",
        "target_label": "Anthropic",
        "provenance": [
            {"document_id": "page_0000", "page_idx": 0, "bbox": [111, 281, 400, 310],
             "alignment_status": "match_exact", "grounded": True}
        ],
    },
    {
        "edge_id": "openai__位于__san_francisco__3",
        "source_node_id": "openai",
        "source_label": "OpenAI",
        "relation": "位于",
        "target_node_id": "san_francisco",
        "target_label": "San Francisco",
        "provenance": [
            {"document_id": "page_0000", "page_idx": 0, "bbox": [111, 311, 723, 340],
             "alignment_status": "match_exact", "grounded": True}
        ],
    },
]

DOCUMENTS = [
    {
        "document_id": "page_0000",
        "page_idx": 0,
        "text": "OpenAI and Anthropic signed a 200 million USD AI safety collaboration agreement in 2024. Sam Altman is the CEO of OpenAI, headquartered in San Francisco. Dario Amodei founded Anthropic and serves as CEO.",
        "bbox": [0, 0, 595, 842],
    }
]


def seed():
    (KG_DIR / "nodes.json").write_text(json.dumps(NODES, ensure_ascii=False, indent=2), encoding="utf-8")
    (KG_DIR / "edges.json").write_text(json.dumps(EDGES, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(KG_DIR / "documents.jsonl", "w", encoding="utf-8") as f:
        for doc in DOCUMENTS:
            f.write(json.dumps(doc, ensure_ascii=False) + "\n")

    # Write graphml
    try:
        import networkx as nx
        G = nx.DiGraph()
        for n in NODES:
            G.add_node(n["node_id"], label=n["label"], entity_type=n["entity_type"])
        for e in EDGES:
            G.add_edge(e["source_node_id"], e["target_node_id"], relation=e["relation"])
        nx.write_graphml(G, str(KG_DIR / "graph.graphml"))
    except Exception as ex:
        print(f"graphml write skipped: {ex}")

    print(f"Mock KG seeded at: {KG_DIR}")
    print(f"KG ID: {KG_ID}")
    return KG_ID


if __name__ == "__main__":
    seed()
