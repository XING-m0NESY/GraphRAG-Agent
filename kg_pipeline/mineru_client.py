"""Thin client for the MinerU cloud "精准解析 API" (batch upload flow).

Ported from `mineru_mvp/mineru_client.py` into kg_pipeline so this component
stays self-contained (no cross-component imports, per the isolation
convention established in kg_pipeline/CLAUDE.md). Logic is unchanged.

Implements exactly the endpoints documented in
docs/mineru-api-spec_v1.0.md (section 2.2 / 4):

  1. POST /api/v4/file-urls/batch        -> apply for a presigned upload URL
  2. PUT  <presigned_url>                -> upload the local file bytes
  3. GET  /api/v4/extract-results/batch/{batch_id}  -> poll for completion
  4. GET  <full_zip_url>                 -> download the result archive

All configuration (base URL, token, default parsing parameters) comes
from environment variables loaded from `.env` -- see that file for the
full list and defaults.
"""

from __future__ import annotations

import dataclasses
import os
import time
import typing

import requests
from dotenv import load_dotenv

load_dotenv()


class MinerUAPIError(RuntimeError):
  """Raised when the MinerU API returns a non-zero `code` or HTTP error."""


def _env_bool(name: str, default: bool) -> bool:
  val = os.getenv(name)
  if val is None:
    return default
  return val.strip().lower() in ("1", "true", "yes", "on")


@dataclasses.dataclass(frozen=True)
class MinerUConfig:
  """Resolved configuration for talking to the MinerU cloud API."""

  base_url: str = os.getenv("MINERU_API_BASE", "https://mineru.net")
  token: str = os.getenv("MINERU_API_TOKEN", "")
  model_version: str = os.getenv("MINERU_MODEL_VERSION", "vlm")
  language: str = os.getenv("MINERU_LANGUAGE", "ch")
  enable_table: bool = _env_bool("MINERU_ENABLE_TABLE", True)
  enable_formula: bool = _env_bool("MINERU_ENABLE_FORMULA", True)
  is_ocr: bool = _env_bool("MINERU_IS_OCR", False)
  poll_interval_seconds: float = float(
      os.getenv("MINERU_POLL_INTERVAL_SECONDS", "5")
  )
  poll_timeout_seconds: float = float(
      os.getenv("MINERU_POLL_TIMEOUT_SECONDS", "600")
  )

  def __post_init__(self) -> None:
    if not self.token:
      raise MinerUAPIError(
          "MINERU_API_TOKEN is not set. Create a token at mineru.net -> "
          "个人中心 -> API 管理, then put it in the .env file."
      )

  @property
  def headers(self) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {self.token}",
        "Content-Type": "application/json",
    }


def _raise_for_business_error(payload: dict[str, typing.Any], context: str) -> None:
  """Raises MinerUAPIError if the API's business-level `code` is non-zero.

  The MinerU API always returns HTTP 200 with a JSON body that carries its
  own `code`/`msg` for business-level errors (see
  docs/mineru-api-spec_v1.0.md section 4.6 for the error-code table), so
  HTTP status alone is not enough.
  """
  code = payload.get("code")
  if code not in (0, None):
    raise MinerUAPIError(
        f"{context} failed: code={code} msg={payload.get('msg')} "
        f"trace_id={payload.get('trace_id')}"
    )


def apply_upload_url(
    config: MinerUConfig,
    file_name: str,
    *,
    data_id: str | None = None,
    page_ranges: str | None = None,
    extra_formats: list[str] | None = None,
) -> tuple[str, str]:
  """Applies for a presigned upload URL via POST /api/v4/file-urls/batch.

  Returns:
    (batch_id, upload_url) -- upload_url is the single presigned URL
    corresponding to `file_name` (this client always submits one file
    per batch, which keeps result polling/lookup unambiguous).
  """
  file_entry: dict[str, typing.Any] = {"name": file_name, "is_ocr": config.is_ocr}
  if data_id:
    file_entry["data_id"] = data_id
  if page_ranges:
    file_entry["page_ranges"] = page_ranges

  body: dict[str, typing.Any] = {
      "enable_formula": config.enable_formula,
      "enable_table": config.enable_table,
      "language": config.language,
      "model_version": config.model_version,
      "files": [file_entry],
  }
  if extra_formats:
    body["extra_formats"] = extra_formats

  resp = requests.post(
      f"{config.base_url}/api/v4/file-urls/batch",
      headers=config.headers,
      json=body,
      timeout=30,
  )
  resp.raise_for_status()
  payload = resp.json()
  _raise_for_business_error(payload, "apply_upload_url")

  data = payload["data"]
  batch_id = data["batch_id"]
  file_urls = data["file_urls"]
  if not file_urls:
    raise MinerUAPIError("apply_upload_url returned no file_urls")
  return batch_id, file_urls[0]


def upload_file(upload_url: str, file_path: str) -> None:
  """Uploads the local file's raw bytes to a presigned URL via HTTP PUT.

  No Authorization header is sent here: the presigned URL itself carries
  the necessary signature, and forwarding the MinerU Bearer token to the
  storage backend would be incorrect.
  """
  with open(file_path, "rb") as f:
    file_bytes = f.read()
  resp = requests.put(upload_url, data=file_bytes, timeout=120)
  resp.raise_for_status()


def poll_batch_result(
    config: MinerUConfig,
    batch_id: str,
    file_name: str,
    *,
    on_tick: typing.Callable[[dict[str, typing.Any]], None] | None = None,
) -> dict[str, typing.Any]:
  """Polls GET /api/v4/extract-results/batch/{batch_id} until terminal state.

  Returns the `extract_result` entry (dict) matching `file_name` once its
  `state` is "done" or "failed".

  Raises:
    MinerUAPIError: on a non-zero business `code`, or if polling exceeds
      `config.poll_timeout_seconds` without reaching a terminal state.
  """
  deadline = time.monotonic() + config.poll_timeout_seconds
  url = f"{config.base_url}/api/v4/extract-results/batch/{batch_id}"

  while True:
    resp = requests.get(url, headers=config.headers, timeout=30)
    resp.raise_for_status()
    payload = resp.json()
    _raise_for_business_error(payload, "poll_batch_result")

    results = payload["data"]["extract_result"]
    entry = next((r for r in results if r.get("file_name") == file_name), None)
    if entry is None:
      raise MinerUAPIError(
          f"No result entry for file_name={file_name!r} in batch {batch_id}"
      )

    if on_tick:
      on_tick(entry)

    state = entry.get("state")
    if state in ("done", "failed"):
      return entry

    if time.monotonic() > deadline:
      raise MinerUAPIError(
          f"Polling timed out after {config.poll_timeout_seconds}s "
          f"(last state={state!r})"
      )

    time.sleep(config.poll_interval_seconds)


def download_zip(zip_url: str, dest_path: str) -> str:
  """Downloads the result archive from `zip_url` to `dest_path`.

  Returns dest_path for convenience.
  """
  resp = requests.get(zip_url, timeout=120)
  resp.raise_for_status()
  with open(dest_path, "wb") as f:
    f.write(resp.content)
  return dest_path
