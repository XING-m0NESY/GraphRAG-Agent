"""End-to-end MinerU MVP pipeline.

Local PDF -> MinerU cloud API (batch-upload flow) -> parsed result saved
locally, following docs/mineru-api-spec.md.

Steps (mirrors docs/mineru-api-spec.md section 2.1):
  1. Load the local sample PDF (generated on first run if missing).
  2. POST /api/v4/file-urls/batch       -> get a presigned upload URL.
  3. PUT  <presigned_url>               -> upload the local PDF bytes.
  4. GET  /api/v4/extract-results/batch/{batch_id}  -> poll until done/failed.
  5. Download `full_zip_url` and extract it locally.
  6. Print a short summary of the parsed output (full.md preview +
     content_list.json type counts) so the run can be sanity-checked
     without manually opening files.

Run with:  python run_pipeline.py
"""

from __future__ import annotations

import collections
import datetime
import json
import os
import pathlib
import sys
import zipfile

import mineru_client as mc
from sample_data.create_sample_pdf import create_sample_pdf

BASE_DIR = pathlib.Path(__file__).parent.resolve()


def _resolve_path(env_value: str) -> pathlib.Path:
  p = pathlib.Path(env_value)
  return p if p.is_absolute() else BASE_DIR / p


def ensure_sample_pdf(config: mc.MinerUConfig) -> pathlib.Path:
  pdf_path = _resolve_path(os.getenv("MINERU_SAMPLE_PDF", "sample_data/sample.pdf"))
  if not pdf_path.exists():
    print(f"[1/6] Sample PDF not found, generating it at: {pdf_path}")
    create_sample_pdf(pdf_path)
  else:
    print(f"[1/6] Using existing sample PDF: {pdf_path}")
  return pdf_path


def make_run_dir() -> pathlib.Path:
  output_root = _resolve_path(os.getenv("MINERU_OUTPUT_DIR", "output"))
  stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
  run_dir = output_root / stamp
  run_dir.mkdir(parents=True, exist_ok=True)
  return run_dir


def save_json(obj, path: pathlib.Path) -> None:
  path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def summarize_result(extracted_dir: pathlib.Path) -> None:
  """Prints a quick sanity-check summary of the unzipped MinerU output."""
  print("\n--- Output file listing ---")
  files = sorted(p.relative_to(extracted_dir) for p in extracted_dir.rglob("*") if p.is_file())
  for f in files:
    print(f"  {f}")

  md_candidates = list(extracted_dir.rglob("full.md"))
  if md_candidates:
    md_text = md_candidates[0].read_text(encoding="utf-8", errors="replace")
    preview = md_text[:500]
    print("\n--- full.md preview (first 500 chars) ---")
    print(preview)
  else:
    print("\n[warn] full.md not found in result archive.")

  content_list_candidates = [
      p for p in extracted_dir.rglob("*content_list.json")
  ]
  if content_list_candidates:
    cl_path = content_list_candidates[0]
    items = json.loads(cl_path.read_text(encoding="utf-8"))
    type_counts = collections.Counter(item.get("type") for item in items)
    print(f"\n--- {cl_path.name} summary ---")
    print(f"  total elements: {len(items)}")
    for type_name, count in type_counts.items():
      print(f"  type={type_name!r}: {count}")
  else:
    print("\n[warn] *_content_list.json not found in result archive.")


def main() -> int:
  config = mc.MinerUConfig()
  pdf_path = ensure_sample_pdf(config)
  run_dir = make_run_dir()
  print(f"Run directory: {run_dir}")

  file_name = pdf_path.name

  print(f"\n[2/6] Applying for upload URL for '{file_name}' "
        f"(model_version={config.model_version}, language={config.language})...")
  batch_id, upload_url = mc.apply_upload_url(config, file_name)
  save_json(
      {"batch_id": batch_id, "upload_url": upload_url},
      run_dir / "01_apply_upload_url.json",
  )
  print(f"      batch_id={batch_id}")

  print(f"\n[3/6] Uploading local file bytes to presigned URL...")
  mc.upload_file(upload_url, str(pdf_path))
  print("      upload complete.")

  print(f"\n[4/6] Polling for parsing result (interval="
        f"{config.poll_interval_seconds}s, timeout={config.poll_timeout_seconds}s)...")

  def on_tick(entry: dict) -> None:
    state = entry.get("state")
    progress = entry.get("extract_progress") or {}
    print(f"      state={state} progress={progress}")

  result_entry = mc.poll_batch_result(config, batch_id, file_name, on_tick=on_tick)
  save_json(result_entry, run_dir / "02_final_result.json")

  if result_entry.get("state") != "done":
    print(f"\n[FAILED] state={result_entry.get('state')} "
          f"err_msg={result_entry.get('err_msg')}")
    print("See docs/mineru-api-spec.md section 4.6 for the error-code table.")
    return 1

  zip_url = result_entry["full_zip_url"]
  zip_path = run_dir / "result.zip"
  print(f"\n[5/6] Downloading result archive from: {zip_url}")
  mc.download_zip(zip_url, str(zip_path))
  print(f"      saved to: {zip_path}")

  extracted_dir = run_dir / "extracted"
  extracted_dir.mkdir(exist_ok=True)
  with zipfile.ZipFile(zip_path) as zf:
    zf.extractall(extracted_dir)
  print(f"      extracted to: {extracted_dir}")

  print("\n[6/6] Summarizing parsed output...")
  summarize_result(extracted_dir)

  print(f"\nDone. All artifacts saved under: {run_dir}")
  return 0


if __name__ == "__main__":
  sys.exit(main())
