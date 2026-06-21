"""BridgePipeline web tool: Flask backend.

Single-page UI (static/index.html) that lets a user upload a PDF and watch,
in real time, the MinerU parse -> LangExtract extraction -> knowledge-graph
build pipeline run, ending with a rendered graph.

Reuses every existing kg_pipeline module unchanged -- this file only adds
a web entrypoint (upload + Server-Sent-Events progress stream) around the
exact same logic `run_pipeline.py` uses, via `pipeline_core.py` and
`mineru_client.py` (see docs/bridge-pipeline-specification-v1.0.md).

Run with (from kg_pipeline/, venv activated):
    python webapp/app.py
Then open http://127.0.0.1:5000/ in a browser.
"""

from __future__ import annotations

import datetime
import json
import pathlib
import sys
import threading
import typing
import uuid
import zipfile

from flask import Flask, Response, jsonify, request, send_from_directory

# Make sibling kg_pipeline modules importable regardless of CWD.
PACKAGE_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(PACKAGE_DIR) not in sys.path:
  sys.path.insert(0, str(PACKAGE_DIR))

import kg_builder  # noqa: E402
import kg_model  # noqa: E402
import langextract as lx  # noqa: E402
import mineru_adapter  # noqa: E402
import mineru_client  # noqa: E402
import pipeline_core  # noqa: E402

if sys.platform == "win32":
  sys.stdout.reconfigure(encoding="utf-8", errors="replace")
  sys.stderr.reconfigure(encoding="utf-8", errors="replace")

OUTPUT_ROOT = PACKAGE_DIR / "output"
ALLOWED_SUFFIX = ".pdf"  # web tool scope: PDF upload only, per the request.

app = Flask(__name__, static_folder=str(pathlib.Path(__file__).parent / "static"))


class Job:
  """One upload's pipeline run: an append-only event log + a wakeup signal.

  `events` holds every event ever pushed so a late-connecting (or
  reconnecting) `EventSource` can replay history before following along
  live; `condition` lets the SSE generator block efficiently between new
  events instead of polling.
  """

  def __init__(self, job_id: str) -> None:
    self.id = job_id
    self.events: list[dict[str, typing.Any]] = []
    self.condition = threading.Condition()
    self.done = False

  def push(self, event_type: str, data: dict[str, typing.Any]) -> None:
    with self.condition:
      self.events.append({"event": event_type, "data": data})
      self.condition.notify_all()

  def mark_done(self) -> None:
    with self.condition:
      self.done = True
      self.condition.notify_all()

  def stream(self) -> typing.Iterator[dict[str, typing.Any]]:
    """Yields every event in order, blocking for new ones until `done`."""
    index = 0
    while True:
      with self.condition:
        while index >= len(self.events) and not self.done:
          self.condition.wait(timeout=30)
        pending = self.events[index:]
        index = len(self.events)
        finished = self.done and index >= len(self.events)
      for event in pending:
        yield event
      if finished and not pending:
        return
      if finished:
        return


JOBS: dict[str, Job] = {}


def run_job(job: Job, pdf_path: pathlib.Path, output_dir: pathlib.Path) -> None:
  """Background-thread body: the full MinerU -> LangExtract -> graph chain.

  Mirrors run_pipeline.py's CLI flow, but (a) calls MinerU itself instead of
  reading an already-parsed content_list.json, and (b) extracts one page at
  a time so `extraction` events can stream out as each page finishes,
  instead of waiting for the whole document.
  """
  try:
    job.push("stage", {"stage": "uploading", "detail": f"received {pdf_path.name}"})

    mineru_config = mineru_client.MinerUConfig()
    job.push("stage", {"stage": "mineru_parsing", "detail": "requesting upload URL"})
    batch_id, upload_url = mineru_client.apply_upload_url(mineru_config, pdf_path.name)
    mineru_client.upload_file(upload_url, str(pdf_path))

    def on_tick(entry: dict[str, typing.Any]) -> None:
      progress = entry.get("extract_progress") or {}
      job.push("mineru_state", {
          "state": entry.get("state"),
          "extracted_pages": progress.get("extracted_pages"),
          "total_pages": progress.get("total_pages"),
      })

    result_entry = mineru_client.poll_batch_result(
        mineru_config, batch_id, pdf_path.name, on_tick=on_tick
    )
    if result_entry.get("state") != "done":
      raise mineru_client.MinerUAPIError(
          result_entry.get("err_msg") or "MinerU parsing failed"
      )

    zip_path = output_dir / "result.zip"
    mineru_client.download_zip(result_entry["full_zip_url"], str(zip_path))
    extracted_dir = output_dir / "extracted"
    extracted_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
      zf.extractall(extracted_dir)

    content_list_paths = [
        p for p in extracted_dir.glob("*content_list.json") if "v2" not in p.name
    ]
    if not content_list_paths:
      raise RuntimeError(
          "MinerU result archive has no *_content_list.json (see "
          "docs/mineru-api-spec_v1.0.md section 2.3)"
      )

    elements = mineru_adapter.load_content_list(content_list_paths[0])
    documents, offset_map = mineru_adapter.build_documents(elements)

    with open(output_dir / "documents.jsonl", "w", encoding="utf-8") as f:
      for doc in documents:
        f.write(json.dumps(
            {"document_id": doc.document_id, "text": doc.text},
            ensure_ascii=False,
        ) + "\n")

    job.push("stage", {
        "stage": "langextract_extracting",
        "detail": f"{len(documents)} page(s) to process",
    })

    lx_config = pipeline_core.build_model_config()
    all_results: list[lx.data.AnnotatedDocument] = []
    for doc in documents:
      result = pipeline_core.extract_documents([doc], lx_config)
      adoc = result[0] if isinstance(result, list) else result
      all_results.append(adoc)
      for extraction in adoc.extractions or []:
        job.push("extraction", {
            "document_id": adoc.document_id,
            "extraction_class": extraction.extraction_class,
            "extraction_text": extraction.extraction_text,
            "attributes": extraction.attributes or {},
            "grounded": extraction.char_interval is not None,
            "alignment_status": (
                extraction.alignment_status.value
                if extraction.alignment_status
                else None
            ),
        })

    job.push("stage", {"stage": "building_graph", "detail": ""})
    backend = kg_model.NetworkXBackend()
    summary = kg_builder.build_graph(all_results, offset_map, backend)
    backend.save(output_dir)
    lx.io.save_annotated_documents(
        all_results,
        output_dir=str(output_dir),
        output_name="extraction_results.jsonl",
        show_progress=False,
    )

    job.push("graph", {
        "nodes": [n.to_dict() for n in backend.nodes],
        "edges": [e.to_dict() for e in backend.edges],
    })
    job.push("stage", {
        "stage": "done",
        "detail": (
            f"{summary.total_extractions} extractions -> "
            f"{len(backend.nodes)} nodes, {len(backend.edges)} edges "
            f"({summary.grounded_count}/{summary.total_extractions} grounded)"
        ),
    })
  except Exception as exc:  # noqa: BLE001 - surface every failure to the UI
    job.push("error", {"message": str(exc)})
    job.push("stage", {"stage": "error", "detail": str(exc)})
  finally:
    job.mark_done()


@app.route("/")
def index() -> Response:
  return send_from_directory(app.static_folder, "index.html")


@app.route("/api/jobs", methods=["POST"])
def create_job():
  file = request.files.get("file")
  if file is None or not file.filename:
    return jsonify({"error": "No file uploaded."}), 400
  if not file.filename.lower().endswith(ALLOWED_SUFFIX):
    return jsonify({"error": "Only .pdf files are supported."}), 400

  job_id = uuid.uuid4().hex[:12]
  stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
  job_output_dir = OUTPUT_ROOT / f"web_{stamp}_{job_id}"
  job_output_dir.mkdir(parents=True, exist_ok=True)
  pdf_path = job_output_dir / file.filename
  file.save(pdf_path)

  job = Job(job_id)
  JOBS[job_id] = job
  thread = threading.Thread(
      target=run_job, args=(job, pdf_path, job_output_dir), daemon=True
  )
  thread.start()

  return jsonify({"job_id": job_id})


@app.route("/api/jobs/<job_id>/events")
def job_events(job_id: str) -> Response:
  job = JOBS.get(job_id)
  if job is None:
    return jsonify({"error": "Unknown job_id."}), 404

  def generate() -> typing.Iterator[str]:
    for event in job.stream():
      payload = json.dumps(event["data"], ensure_ascii=False)
      yield f"event: {event['event']}\ndata: {payload}\n\n"

  return Response(
      generate(),
      mimetype="text/event-stream",
      headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
  )


if __name__ == "__main__":
  OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
  app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
