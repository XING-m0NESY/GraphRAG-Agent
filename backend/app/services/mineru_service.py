"""MinerU Cloud API client — correct endpoints per docs/mineru-api-spec_v1.0.md."""
from __future__ import annotations
import time
import zipfile
from pathlib import Path
from typing import Callable

import httpx

from app.config import settings


class MinerUError(Exception):
    pass


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {settings.MINERU_API_TOKEN}",
        "Content-Type": "application/json",
    }


def apply_upload_url(filename: str, page_ranges: str | None = None) -> tuple[str, str]:
    """POST /api/v4/file-urls/batch — returns (batch_id, upload_url)."""
    file_entry: dict = {"name": filename, "is_ocr": False}
    if page_ranges:
        file_entry["page_ranges"] = page_ranges

    payload = {
        "enable_formula": True,
        "enable_table": True,
        "language": "ch",
        "model_version": "vlm",
        "files": [file_entry],
    }

    url = f"{settings.MINERU_API_BASE}/api/v4/file-urls/batch"
    resp = httpx.post(url, json=payload, headers=_headers(), timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != 0:
        raise MinerUError(f"MinerU apply_upload_url failed: {data}")

    batch_id = data["data"]["batch_id"]
    file_urls = data["data"]["file_urls"]
    if not file_urls:
        raise MinerUError("apply_upload_url returned no file_urls")
    return batch_id, file_urls[0]


def upload_file(upload_url: str, file_path: str) -> None:
    """PUT file bytes to the pre-signed URL (no auth header)."""
    with open(file_path, "rb") as f:
        content = f.read()
    resp = httpx.put(upload_url, content=content, timeout=120)
    resp.raise_for_status()


def poll_batch_result(
    batch_id: str,
    filename: str,
    on_tick: Callable[[dict], None] | None = None,
    timeout: int = 600,
    interval: int = 5,
) -> dict:
    """GET /api/v4/extract-results/batch/{batch_id} — polls until done/failed."""
    deadline = time.time() + timeout
    url = f"{settings.MINERU_API_BASE}/api/v4/extract-results/batch/{batch_id}"

    while time.time() < deadline:
        resp = httpx.get(url, headers=_headers(), timeout=30)
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") != 0:
            raise MinerUError(f"MinerU poll failed: {data}")

        results = data["data"]["extract_result"]
        entry = next((r for r in results if r.get("file_name") == filename), None)
        if entry is None:
            raise MinerUError(f"No result entry for file_name={filename!r} in batch {batch_id}")

        if on_tick:
            on_tick(entry)

        state = entry.get("state", "")
        if state == "done":
            return entry
        if state == "failed":
            raise MinerUError(f"MinerU task failed: {entry.get('err_msg')}")

        time.sleep(interval)

    raise MinerUError(f"MinerU polling timed out after {timeout}s")


def download_zip(zip_url: str, dest_path: str) -> None:
    """Download the result zip file."""
    with httpx.stream("GET", zip_url, timeout=120) as r:
        r.raise_for_status()
        with open(dest_path, "wb") as f:
            for chunk in r.iter_bytes(chunk_size=8192):
                f.write(chunk)


def extract_zip(zip_path: str, extract_dir: str) -> list[Path]:
    """Extract zip and return paths of *_content_list.json files."""
    dest = Path(extract_dir)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(dest)
    return list(dest.rglob("*content_list.json"))
