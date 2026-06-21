"""BridgePipeline CLI: MinerU content_list.json -> LangExtract -> graph.

Thin CLI wrapper around the shared logic in `pipeline_core.py` (model
config + extraction schema, also used by `webapp/app.py`) and the existing
`mineru_adapter.py` / `kg_builder.py` / `kg_model.py` modules. Behavior and
output are unchanged from the original single-file version -- this refactor
only moved the LangExtract config/schema into `pipeline_core.py` so the web
tool can reuse it without duplicating (and risking drift from) this file.

  MinerU *_content_list.json
    -> mineru_adapter.build_documents()      [Document list + offset_map]
    -> pipeline_core.extract_documents()      [grounded entity/relationship extraction]
    -> kg_builder.build_graph()                [resolves head/tail -> graph]
    -> NetworkXBackend.save()                  [graph.graphml + nodes.json + edges.json]

See docs/mineru-api-spec_v1.0.md and docs/langextract-spec-v1.0.md for the
upstream contracts this script depends on.

Run with:  python run_pipeline.py --mineru-content-list <path to *_content_list.json>
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys

import langextract as lx
from dotenv import load_dotenv

import kg_builder
import kg_model
import mineru_adapter
import pipeline_core

# Windows consoles often default to the legacy GBK/cp936 codepage, which
# cannot encode some characters this script prints (CJK punctuation, etc).
if sys.platform == "win32":
  sys.stdout.reconfigure(encoding="utf-8", errors="replace")
  sys.stderr.reconfigure(encoding="utf-8", errors="replace")

load_dotenv()

BASE_DIR = pathlib.Path(__file__).parent.resolve()


def parse_args() -> argparse.Namespace:
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument(
      "--mineru-content-list",
      required=True,
      help="Path to a MinerU *_content_list.json file (see "
      "docs/mineru-api-spec_v1.0.md section 2.4/4.2).",
  )
  parser.add_argument(
      "--output-dir",
      default=None,
      help="Output directory for this run's artifacts. Defaults to "
      "kg_pipeline/output/<timestamp>/.",
  )
  return parser.parse_args()


def main() -> int:
  args = parse_args()

  output_dir = (
      pathlib.Path(args.output_dir)
      if args.output_dir
      else BASE_DIR / "output" / datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
  )
  output_dir.mkdir(parents=True, exist_ok=True)

  print(f"[1/5] Loading MinerU content_list.json: {args.mineru_content_list}")
  elements = mineru_adapter.load_content_list(args.mineru_content_list)
  documents, offset_map = mineru_adapter.build_documents(elements)
  print(f"      {len(elements)} elements -> {len(documents)} page-document(s)")

  with open(output_dir / "documents.jsonl", "w", encoding="utf-8") as f:
    for doc in documents:
      f.write(json.dumps(
          {"document_id": doc.document_id, "text": doc.text},
          ensure_ascii=False,
      ) + "\n")
  print(f"      saved adapted documents to: {output_dir / 'documents.jsonl'}")

  config = pipeline_core.build_model_config()
  print(f"\n[2/5] Calling DeepSeek ({config.model_id} via provider="
        f"{config.provider!r}) for {len(documents)} document(s)...")
  results = pipeline_core.extract_documents(documents, config)
  if not isinstance(results, list):
    results = [results]
  total_extractions = sum(len(r.extractions or []) for r in results)
  print(f"      received {total_extractions} extraction(s) across "
        f"{len(results)} document(s)")

  print(f"\n[3/5] Saving extraction_results.jsonl...")
  lx.io.save_annotated_documents(
      results,
      output_dir=str(output_dir),
      output_name="extraction_results.jsonl",
      show_progress=False,
  )
  print(f"      saved to: {output_dir / 'extraction_results.jsonl'}")

  print(f"\n[4/5] Building knowledge graph...")
  backend = kg_model.NetworkXBackend()
  summary = kg_builder.build_graph(results, offset_map, backend)
  backend.save(output_dir)
  print(f"      saved graph.graphml / nodes.json / edges.json to: {output_dir}")

  print(f"\n[5/5] Summary:")
  print(f"      pages processed:        {len(documents)}")
  print(f"      total extractions:      {summary.total_extractions}")
  print(f"        entity:                {summary.entity_count}")
  print(f"        relationship:          {summary.relationship_count}")
  print(f"        skipped unknown class: {summary.skipped_unknown_class}")
  print(f"      grounded extractions:    {summary.grounded_count}/"
        f"{summary.total_extractions}")
  print(f"      unresolved head/tail:    {summary.unresolved_head_tail}")
  print(f"      graph nodes:             {len(backend.nodes)}"
        f" (provisional: {sum(1 for n in backend.nodes if n.provisional)})")
  print(f"      graph edges:             {len(backend.edges)}")

  return 0


if __name__ == "__main__":
  raise SystemExit(main())
