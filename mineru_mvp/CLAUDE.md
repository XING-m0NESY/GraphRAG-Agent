# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## ⚠️ Mandatory: activate the local virtual environment first

This directory (`mineru_mvp/`) is an **isolated component** with its own dependency set
(`requests`, `python-dotenv` — see `requirements.txt`), kept separate from any other
project/component under `C:\GraphRAG-Agent` (e.g. `langextract/`) to avoid dependency
conflicts ("environment pollution") between components.

**Before running ANY Python command in this folder** (the pipeline script, ad-hoc
debugging, a REPL, etc.), you MUST first activate the `.venv` virtual environment that
lives in this same folder. Do not run `python ...` against the system/global interpreter
from this directory.

### How to activate

```powershell
# PowerShell (default on this machine)
cd C:\GraphRAG-Agent\mineru_mvp
.\.venv\Scripts\Activate.ps1
```

```bash
# Git Bash / WSL / POSIX-style shell
cd /c/GraphRAG-Agent/mineru_mvp
source .venv/Scripts/activate
```

You'll know it worked when the prompt is prefixed with `(.venv)`.

### Equivalent one-shot alternative (no activation needed)

If activating is inconvenient (e.g. a single non-interactive command), call the venv's
interpreter directly instead — this is equivalent to activating first:

```powershell
.\.venv\Scripts\python.exe run_pipeline.py
```

### If `.venv` does not exist yet

It must be created with `uv` (not plain `venv`/`virtualenv`), to stay consistent with how
this component's environment was set up:

```powershell
cd C:\GraphRAG-Agent\mineru_mvp
uv venv .venv --python 3.10
uv pip install -r requirements.txt --python .venv
```

### Never do this

- Do **not** `pip install -r requirements.txt` into the global/system Python from this
  folder — that is exactly the cross-component dependency pollution this `.venv` exists
  to prevent.
- Do **not** reuse this `.venv` for other components (e.g. `langextract/`). Each
  component under `C:\GraphRAG-Agent` that needs isolation should get its own `.venv`.
- Do **not** commit `.venv/` (already covered by `.gitignore`).

---

## Project overview

`mineru_mvp/` is the MVP validation pipeline for the MinerU cloud API ("精准解析 API"),
used as the document-parsing front end that feeds `langextract/` in this repo's
multimodal RAG / GraphRAG system. It is intentionally self-contained: its own `.env`,
its own dependencies, its own `.venv`, no shared state with `langextract/`.

Full behavioral/API spec: see [`../docs/mineru-api-spec_v1.0.md`](../docs/mineru-api-spec_v1.0.md)
(authoritative — corrected against real API responses) and the superseded
[`../docs/mineru-api-spec.md`](../docs/mineru-api-spec.md).

## Common commands

All commands below assume the venv is already activated as described above.

```powershell
# Install/refresh dependencies into the venv
uv pip install -r requirements.txt --python .venv

# (Re)generate the sample test PDF (no external deps required)
python sample_data/create_sample_pdf.py

# Run the full pipeline: local PDF -> upload -> poll -> download -> extract -> summarize
python run_pipeline.py
```

## Key files

| File | Purpose |
|---|---|
| `.env` | All external config: API base URL, `MINERU_API_TOKEN`, default parse params. Contains a real secret — never commit. |
| `mineru_client.py` | Thin MinerU API client (`apply_upload_url`, `upload_file`, `poll_batch_result`, `download_zip`). |
| `run_pipeline.py` | Main entrypoint, orchestrates the end-to-end run. |
| `sample_data/create_sample_pdf.py` | Generates `sample_data/sample.pdf`, a dependency-free hand-built minimal PDF. |
| `output/<timestamp>/` | Per-run artifacts (raw API responses, `result.zip`, `extracted/`). Git-ignored. |

## Conventions

- Configuration only via `.env` (loaded with `python-dotenv`) — never hardcode the token
  or base URL in source.
- Network calls go through `mineru_client.py`; `run_pipeline.py` should stay
  orchestration-only and not call `requests` directly.
- Any new script added to this folder must be run with this `.venv`'s interpreter, per
  the mandatory rule at the top of this file.
