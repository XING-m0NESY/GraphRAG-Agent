# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

This directory (`kg_pipeline/`) implements **BridgePipeline** -- the MinerU → LangExtract
→ knowledge-graph bridge component. Full spec: `../docs/bridge-pipeline-specification-v1.0.md`.

## ⚠️ Mandatory: activate the local virtual environment first

Whenever BridgePipeline is started (`run_pipeline.py`, or any ad-hoc script/REPL in this
folder), the local `.venv` **must** be activated first. This directory is an **isolated
component** with its own dependency set
(`langextract` installed in editable mode from `../langextract` with the `[all]` extra,
plus `networkx` and `python-dotenv` — see `requirements.txt`), kept separate from
`mineru_mvp/` and `langextract_src/` to avoid cross-component dependency pollution.

**Before running ANY Python command in this folder** (the pipeline script, ad-hoc
debugging, a REPL, etc.), you MUST first activate the `.venv` virtual environment that
lives in this same folder. Do not run `python ...` against the system/global interpreter,
and do not reuse `mineru_mvp/.venv` or `langextract_src/.venv` for this folder.

### How to activate

```powershell
cd C:\GraphRAG-Agent\kg_pipeline
.\.venv\Scripts\Activate.ps1
```

```bash
cd /c/GraphRAG-Agent/kg_pipeline
source .venv/Scripts/activate
```

### Equivalent one-shot alternative (no activation needed)

```powershell
.\.venv\Scripts\python.exe run_pipeline.py --mineru-content-list <path>
```

### If `.venv` does not exist yet

```powershell
cd C:\GraphRAG-Agent\kg_pipeline
uv venv .venv --python 3.10
uv pip install -r requirements.txt --python .venv
uv pip install -e "C:\GraphRAG-Agent\langextract[all]" --python .venv
```

### Never do this

- Do **not** `pip install` into the global/system Python from this folder.
- Do **not** reuse this `.venv` for other components, and don't reuse another
  component's `.venv` for this one.
- Do **not** commit `.venv/` or `.env` (already covered by `.gitignore`).

---

## Project overview

`kg_pipeline/` is the integration layer that connects two already-validated, independent
components in this repo's multimodal RAG / GraphRAG system:

- `../mineru_mvp/` — parses raw documents (PDF/DOCX/...) via the MinerU cloud API,
  producing `*_content_list.json` (see `../docs/mineru-api-spec_v1.0.md`).
- `../langextract_src/` — validated the DeepSeek-via-OpenAI-Provider extraction pattern
  (see `../docs/langextract-spec-v1.0.md`).

`kg_pipeline/` adapts MinerU's `content_list.json` into LangExtract `Document` objects
(preserving `page_idx`/`bbox` provenance), runs grounded entity/relationship extraction,
and builds a knowledge graph (NetworkX, exported as GraphML + JSON).

Full design rationale: see `../docs/bridge-pipeline-specification-v1.0.md`, and the
upstream contracts `../docs/mineru-api-spec_v1.0.md` + `../docs/langextract-spec-v1.0.md`.

## Common commands

```powershell
# CLI: run against an existing MinerU output directory's content_list.json
python run_pipeline.py --mineru-content-list "..\mineru_mvp\output\<ts>\extracted\<uuid>_content_list.json"

# Web tool: upload a PDF in the browser and watch the pipeline run live.
# Still requires the .venv activation rule above -- this is just another
# entrypoint into the same component, not a separate one.
python webapp\app.py
# then open http://127.0.0.1:5000/
```

## Key files

| File | Purpose |
|---|---|
| `.env` | `DEEPSEEK_API_KEY`/`DEEPSEEK_BASE_URL`/`DEEPSEEK_MODEL_ID` + `MINERU_API_TOKEN`/`MINERU_API_BASE`/... (the latter only needed for `webapp/`, which calls MinerU itself). Self-contained, doesn't read sibling `.env` files. |
| `mineru_client.py` | Ported from `mineru_mvp/mineru_client.py` (apply_upload_url/upload_file/poll_batch_result/download_zip), used only by `webapp/app.py`. |
| `mineru_adapter.py` | MinerU `content_list.json` -> `list[lx.data.Document]` (grouped by `page_idx`) + an offset->bbox provenance map. |
| `pipeline_core.py` | Shared LangExtract config: few-shot `EXAMPLES`/`PROMPT_DESCRIPTION`, `build_model_config()`, `extract_documents()`. Used by both `run_pipeline.py` and `webapp/app.py` — **edit here, not in both places**, to keep CLI and web results from drifting apart. |
| `kg_model.py` | `GraphBackend` abstract interface + `NetworkXBackend` implementation (nodes/edges -> GraphML + JSON). |
| `kg_builder.py` | `list[AnnotatedDocument]` + provenance map -> graph (entity nodes, relationship edges resolved via `head`/`tail` attributes). |
| `run_pipeline.py` | CLI entrypoint (consumes an *already-parsed* `content_list.json`). |
| `webapp/app.py` | Flask backend: PDF upload triggers MinerU parsing itself, streams progress/extractions/graph to the browser over Server-Sent Events. |
| `webapp/static/index.html` | Single-page frontend (upload form + live extraction table + vis-network graph canvas). No build step. |
| `output/<timestamp>/` or `output/web_<timestamp>_<job_id>/` | Per-run artifacts: `documents.jsonl`, `extraction_results.jsonl`, `graph.graphml`, `nodes.json`, `edges.json` (web runs additionally keep `result.zip`/`extracted/`, the raw MinerU download). Git-ignored. |

## Conventions / mandatory LangExtract parameters (see `../docs/langextract-spec-v1.0.md` §4/5)

This component targets DeepSeek through LangExtract's OpenAI provider, which requires
three non-default parameters on every `lx.extract()` call — do not drop these when
modifying `run_pipeline.py`:

1. `config=factory.ModelConfig(model_id=..., provider="openai", provider_kwargs={...})`
   — explicit provider override (`deepseek-chat` would otherwise match the Ollama
   provider's `^deepseek` pattern).
2. `use_schema_constraints=False` — DeepSeek only documents the `json_object`
   response-format mode, not OpenAI's strict `json_schema` structured outputs.
3. `tokenizer=langextract.core.tokenizer.UnicodeTokenizer()` — required for Chinese
   text grounding; the default `RegexTokenizer` merges CJK runs into one token and
   breaks `char_interval` alignment almost entirely.

## `webapp/static/index.html` gotcha: vis-network needs a fixed pixel height

Don't set the vis-network `options.height` to `"100%"` (or rely on the `#graph` div's
flex-computed height alone). Across multiple browsers this reproducibly resulted in the
`vis.Network` constructing successfully (no JS error, `graphSummary` text updates
correctly with the right node/edge counts) but the `<canvas>` itself rendering at zero
visible size -- i.e. the graph silently "disappears" even though the data and the network
object are both fine. Fix: always give `options.height` an explicit pixel value (currently
`"480px"`), never a percentage.
