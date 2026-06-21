# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## ⚠️ Mandatory: activate the local virtual environment first

This directory (`langextract_src/`) is an **isolated component** with its own dependency
set (`langextract` installed in editable mode from `../langextract`, plus `openai`,
`pytest`, `python-dotenv` — see the `uv pip install -e "...langextract[test,all]"`
command below), kept separate from any other project/component under
`C:\GraphRAG-Agent` (e.g. `mineru_mvp/`) to avoid dependency conflicts
("environment pollution") between components.

**Before running ANY Python command in this folder** (the pipeline script, ad-hoc
debugging, a REPL, running the `langextract` test suite, etc.), you MUST first activate
the `.venv` virtual environment that lives in this same folder. Do not run `python ...`
against the system/global interpreter from this directory.

### How to activate

```powershell
# PowerShell (default on this machine)
cd C:\GraphRAG-Agent\langextract_src
.\.venv\Scripts\Activate.ps1
```

```bash
# Git Bash / WSL / POSIX-style shell
cd /c/GraphRAG-Agent/langextract_src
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
this component's environment was set up, and `langextract` must be installed in
**editable mode** from the sibling source checkout so source edits take effect without
reinstalling:

```powershell
cd C:\GraphRAG-Agent\langextract_src
uv venv .venv --python 3.10
uv pip install -e "C:\GraphRAG-Agent\langextract[test,all]" --python .venv
```

### Never do this

- Do **not** `pip install` into the global/system Python from this folder — that is
  exactly the cross-component dependency pollution this `.venv` exists to prevent.
- Do **not** reuse this `.venv` for other components (e.g. `mineru_mvp/`). Each
  component under `C:\GraphRAG-Agent` that needs isolation should get its own `.venv`.
- Do **not** commit `.venv/` or `.env` (already covered by `.gitignore` — `.env`
  contains a real DeepSeek API key once filled in).

---

## Project overview

`langextract_src/` is the MVP/functional-test harness for the `langextract` component
(source at `../langextract`, installed here in editable mode) in this repo's multimodal
RAG / GraphRAG system. LangExtract is the "text → grounded structured extraction" stage
that consumes plain text (e.g. produced by MinerU document parsing, see `../mineru_mvp/`)
and emits character-position-grounded entities/relationships.

Full behavioral/API spec: see
[`../docs/langextract-spec-v1.0.md`](../docs/langextract-spec-v1.0.md) (authoritative —
corrected and expanded against a real DeepSeek run) and the superseded
[`../docs/langextract-spec.md`](../docs/langextract-spec.md).

## Common commands

All commands below assume the venv is already activated as described above.

```powershell
# Install/refresh dependencies into the venv (editable + test + openai extras)
uv pip install -e "C:\GraphRAG-Agent\langextract[test,all]" --python .venv

# Run the offline unit test suite (no API key required)
python -m pytest C:\GraphRAG-Agent\langextract\tests -m "not live_api" -q

# Run the MVP pipeline: simulated text -> DeepSeek (OpenAI provider) -> JSONL + HTML
python run_pipeline.py
```

## Key files

| File | Purpose |
|---|---|
| `.env` | All external config: `DEEPSEEK_API_KEY` / `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL_ID` (plus unused placeholders for Gemini/OpenAI/Ollama). Contains a real secret — never commit. |
| `run_pipeline.py` | Main entrypoint: builds the DeepSeek `factory.ModelConfig`, runs `lx.extract(...)`, saves JSONL + HTML. |
| `output/<timestamp>/` | Per-run artifacts (`extraction_results.jsonl`, `visualization.html`). Git-ignored. |

## Conventions / known gotchas (see `langextract-spec-v1.0.md` §4 for full detail)

- **Provider routing**: any `model_id` starting with `deepseek` matches the *Ollama*
  provider's regex by default. Always force `factory.ModelConfig(provider="openai", ...)`
  when targeting an OpenAI-compatible third-party endpoint whose name collides with
  another provider's pattern.
- **Schema constraints**: pass `use_schema_constraints=False` for OpenAI-compatible
  providers that don't document support for OpenAI's strict `json_schema` structured
  outputs (DeepSeek only documents `{"type": "json_object"}`).
- **CJK text grounding**: pass `tokenizer=langextract.core.tokenizer.UnicodeTokenizer()`
  whenever the input text is Chinese/Japanese/Korean. The default `RegexTokenizer` merges
  runs of CJK characters into one token and grounding (`char_interval`) silently fails for
  almost every extraction otherwise.
- **Windows console encoding**: scripts that print CJK text/emoji should call
  `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` to avoid
  `UnicodeEncodeError` under the default GBK/cp936 codepage.
