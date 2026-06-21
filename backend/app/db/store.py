"""In-memory store for files, jobs, KGs, and QA sessions."""
from __future__ import annotations
import threading
from typing import Any

_lock = threading.Lock()

_files: dict[str, dict] = {}       # file_id -> FileInfo dict
_jobs: dict[str, dict] = {}        # job_id  -> IndexingJob dict
_kgs: dict[str, dict] = {}         # kg_id   -> KG metadata dict
_sessions: dict[str, dict] = {}    # session_id -> SessionInfo dict
_turns: dict[str, list[dict]] = {} # session_id -> list of turns


def save_file(file_id: str, data: dict) -> None:
    with _lock:
        _files[file_id] = data


def get_file(file_id: str) -> dict | None:
    return _files.get(file_id)


def list_files() -> list[dict]:
    return list(_files.values())


def delete_file(file_id: str) -> bool:
    with _lock:
        return _files.pop(file_id, None) is not None


def save_job(job_id: str, data: dict) -> None:
    with _lock:
        _jobs[job_id] = data


def get_job(job_id: str) -> dict | None:
    return _jobs.get(job_id)


def list_jobs() -> list[dict]:
    return list(_jobs.values())


def save_kg(kg_id: str, data: dict) -> None:
    with _lock:
        _kgs[kg_id] = data


def get_kg(kg_id: str) -> dict | None:
    return _kgs.get(kg_id)


def list_kgs() -> list[dict]:
    return list(_kgs.values())


def delete_kg(kg_id: str) -> bool:
    with _lock:
        return _kgs.pop(kg_id, None) is not None


def save_session(session_id: str, data: dict) -> None:
    with _lock:
        _sessions[session_id] = data
        if session_id not in _turns:
            _turns[session_id] = []


def get_session(session_id: str) -> dict | None:
    return _sessions.get(session_id)


def list_sessions() -> list[dict]:
    return list(_sessions.values())


def delete_session(session_id: str) -> bool:
    with _lock:
        _turns.pop(session_id, None)
        return _sessions.pop(session_id, None) is not None


def add_turn(session_id: str, turn: dict) -> None:
    with _lock:
        _turns.setdefault(session_id, []).append(turn)
        if session_id in _sessions:
            _sessions[session_id]["turn_count"] = len(_turns[session_id])


def get_turns(session_id: str) -> list[dict]:
    return _turns.get(session_id, [])
