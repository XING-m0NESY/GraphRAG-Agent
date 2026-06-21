"""Full interface tests — seeds a mock KG via API registration endpoint."""
import json
import sys
import time
import httpx

BASE = "http://localhost:8080/api/v1"
H = {"Authorization": "Bearer dev-api-key"}
RESULTS: list[tuple[str, bool]] = []


def check(label: str, r: httpx.Response, expected: int = 200, code: int = 0) -> bool:
    ok = r.status_code == expected
    if ok and code is not None:
        try:
            body_code = r.json().get("code")
            if body_code != code:
                ok = False
        except Exception:
            pass
    symbol = "PASS" if ok else "FAIL"
    try:
        body_code = r.json().get("code", "?")
    except Exception:
        body_code = "?"
    print(f"[{symbol}] [{r.status_code}] {label}  (code={body_code})")
    RESULTS.append((label, ok))
    return ok


def register_mock_kg() -> str | None:
    """Register mock KG via the internal store endpoint."""
    import httpx
    kg_meta = {
        "kg_id": "kg_test_mock_001",
        "kg_name": "AI公司关系图谱（Mock）",
        "source_file_id": None,
        "source_filename": "mock_data.txt",
        "output_dir": "./output/kg_test_mock_001",
        "node_count": 5,
        "edge_count": 4,
        "document_count": 1,
        "entity_type_distribution": {"Organization": 2, "Person": 2, "Location": 1},
        "entity_types": {"Organization": 2, "Person": 2, "Location": 1},
        "relation_types": ["签署协议", "任职于", "创立", "位于"],
        "grounded_percent": 100.0,
        "created_at": "2026-06-19T00:00:00+00:00",
    }
    r = httpx.post(f"{BASE}/internal/kg/register", json=kg_meta, headers=H, timeout=10)
    if r.status_code == 200:
        return kg_meta["kg_id"]
    return None


def main():
    print("=" * 65)
    print("GraphRAG-Agent API 完整接口测试（含 KG / QA 端点）")
    print("=" * 65)

    # ─── 系统接口 ──────────────────────────────────────────────────
    r = httpx.get(f"{BASE}/system/health", headers=H, timeout=10)
    check("GET /system/health", r)
    r = httpx.get(f"{BASE}/system/supported-formats", headers=H, timeout=10)
    check("GET /system/supported-formats", r)

    # ─── 文档管理 ──────────────────────────────────────────────────
    r = httpx.get(f"{BASE}/documents", headers=H, timeout=10)
    check("GET /documents", r)

    content = b"OpenAI and Anthropic signed an AI safety agreement. Sam Altman is OpenAI CEO."
    files = {"file": ("test.txt", content, "text/plain")}
    r = httpx.post(f"{BASE}/documents/upload", files=files, data={"display_name": "test.txt"}, headers=H, timeout=10)
    check("POST /documents/upload", r)
    file_id = r.json().get("data", {}).get("file_id") if r.status_code == 200 else None

    bad_files = {"file": ("bad.xlsx", b"data", "application/octet-stream")}
    r = httpx.post(f"{BASE}/documents/upload", files=bad_files, headers=H, timeout=10)
    ok = r.status_code == 200 and r.json().get("code") == 422
    RESULTS.append(("POST /documents/upload (bad fmt → 422)", ok))
    symbol = "PASS" if ok else "FAIL"
    print(f"[{symbol}] POST /documents/upload (bad fmt → 422)")

    if file_id:
        r = httpx.get(f"{BASE}/documents/{file_id}", headers=H, timeout=10)
        check(f"GET /documents/{{file_id}}", r)

    r = httpx.get(f"{BASE}/documents/f_notexist", headers=H, timeout=10)
    check("GET /documents/f_notexist → 404", r, expected=404, code=None)

    # ─── 索引流水线 ────────────────────────────────────────────────
    job_id = None
    if file_id:
        r = httpx.post(f"{BASE}/index/jobs", json={"file_id": file_id, "options": {"kg_name": "TestKG"}}, headers=H, timeout=10)
        check("POST /index/jobs", r)
        job_id = r.json().get("data", {}).get("job_id") if r.status_code == 200 else None

    r = httpx.get(f"{BASE}/index/jobs", headers=H, timeout=10)
    check("GET /index/jobs", r)

    if job_id:
        r = httpx.get(f"{BASE}/index/jobs/{job_id}", headers=H, timeout=10)
        check("GET /index/jobs/{job_id}", r)

        r = httpx.delete(f"{BASE}/index/jobs/{job_id}", headers=H, timeout=10)
        check("DELETE /index/jobs/{job_id}", r)

    # ─── 删除文件 ──────────────────────────────────────────────────
    if file_id:
        r = httpx.delete(f"{BASE}/documents/{file_id}", headers=H, timeout=10)
        check("DELETE /documents/{file_id}", r)

    # ─── 知识图谱（使用磁盘上已有的 mock KG）─────────────────────
    # The mock KG is on disk at output/kg_test_mock_001/
    # We need to inject it into the in-memory store
    # Use the /admin/kg endpoint we'll add, or use an upload trick
    KG_ID = "kg_test_mock_001"

    r = httpx.get(f"{BASE}/kg", headers=H, timeout=10)
    check("GET /kg", r)
    existing_kgs = {k["kg_id"] for k in r.json().get("data", {}).get("items", [])} if r.status_code == 200 else set()
    print(f"      KGs in store: {existing_kgs}")

    if KG_ID not in existing_kgs:
        print(f"      [INFO] Mock KG not yet registered — injecting via debug endpoint")
        # Try debug registration
        r2 = httpx.post(f"{BASE}/internal/kg/register", json={
            "kg_id": KG_ID,
            "kg_name": "Mock AI KG",
            "output_dir": f"./output/{KG_ID}",
            "node_count": 5, "edge_count": 4,
            "document_count": 1,
            "entity_type_distribution": {"Organization": 2, "Person": 2, "Location": 1},
            "entity_types": {"Organization": 2, "Person": 2, "Location": 1},
            "relation_types": ["签署协议", "任职于", "创立", "位于"],
            "grounded_percent": 100.0,
            "created_at": "2026-06-19T00:00:00+00:00",
        }, headers=H, timeout=10)
        if r2.status_code == 200:
            print(f"      Registered KG via debug endpoint")
        else:
            print(f"      [WARN] Could not register mock KG: {r2.status_code} {r2.text[:100]}")

        # Reload KG list
        r = httpx.get(f"{BASE}/kg", headers=H, timeout=10)
        existing_kgs = {k["kg_id"] for k in r.json().get("data", {}).get("items", [])} if r.status_code == 200 else set()

    if KG_ID in existing_kgs:
        r = httpx.get(f"{BASE}/kg/{KG_ID}/summary", headers=H, timeout=10)
        check("GET /kg/{kg_id}/summary", r)
        if r.status_code == 200:
            d = r.json()["data"]
            print(f"      nodes={d.get('node_count')} edges={d.get('edge_count')}")

        r = httpx.get(f"{BASE}/kg/{KG_ID}/nodes", headers=H, timeout=10)
        check("GET /kg/{kg_id}/nodes", r)
        node_id = None
        if r.status_code == 200:
            items = r.json()["data"]["items"]
            print(f"      total nodes: {len(items)}")
            if items:
                node_id = items[0]["node_id"]

        r = httpx.get(f"{BASE}/kg/{KG_ID}/edges", headers=H, timeout=10)
        check("GET /kg/{kg_id}/edges", r)
        if r.status_code == 200:
            print(f"      total edges: {len(r.json()['data']['items'])}")

        r = httpx.get(f"{BASE}/kg/{KG_ID}/search", params={"q": "OpenAI"}, headers=H, timeout=10)
        check("GET /kg/{kg_id}/search?q=OpenAI", r)
        if r.status_code == 200:
            print(f"      matched: {r.json()['data']['matched_count']}")

        if node_id:
            r = httpx.get(f"{BASE}/kg/{KG_ID}/nodes/{node_id}/relations", headers=H, timeout=10)
            check("GET /kg/{kg_id}/nodes/{node_id}/relations", r)

        r = httpx.get(f"{BASE}/kg/{KG_ID}/path", params={"from_node": "openai", "to_node": "san_francisco"}, headers=H, timeout=10)
        check("GET /kg/{kg_id}/path", r)
        if r.status_code == 200:
            print(f"      path: {r.json()['data']}")

        r = httpx.get(f"{BASE}/kg/{KG_ID}/source/page_0000", headers=H, timeout=10)
        check("GET /kg/{kg_id}/source/{document_id}", r)
        if r.status_code == 200:
            print(f"      source text: {r.json()['data']['text'][:60]}...")

    # ─── 问答接口 ──────────────────────────────────────────────────
    r = httpx.get(f"{BASE}/qa/sessions", headers=H, timeout=10)
    check("GET /qa/sessions", r)

    session_id = None
    if KG_ID in existing_kgs:
        r = httpx.post(f"{BASE}/qa/sessions", json={"kg_id": KG_ID, "session_name": "Test"}, headers=H, timeout=10)
        check("POST /qa/sessions", r)
        if r.status_code == 200:
            session_id = r.json()["data"]["session_id"]

    if session_id:
        r = httpx.get(f"{BASE}/qa/sessions/{session_id}/turns", headers=H, timeout=10)
        check("GET /qa/sessions/{session_id}/turns", r)

        r = httpx.get(f"{BASE}/qa/sessions", params={"kg_id": KG_ID}, headers=H, timeout=10)
        check("GET /qa/sessions?kg_id=...", r)

        r = httpx.delete(f"{BASE}/qa/sessions/{session_id}", headers=H, timeout=10)
        check("DELETE /qa/sessions/{session_id}", r)

    if KG_ID in existing_kgs:
        r = httpx.delete(f"{BASE}/kg/{KG_ID}", headers=H, timeout=10)
        check("DELETE /kg/{kg_id}", r)

    # ─── 汇总 ──────────────────────────────────────────────────────
    print()
    print("=" * 65)
    passed = sum(1 for _, ok in RESULTS if ok)
    total = len(RESULTS)
    print(f"接口测试结果：{passed}/{total} 通过")
    failed_items = [(l, o) for l, o in RESULTS if not o]
    if failed_items:
        print("失败项：")
        for label, _ in failed_items:
            print(f"  FAIL {label}")
    else:
        print("全部通过！")
    print("=" * 65)
    return 0 if not failed_items else 1


if __name__ == "__main__":
    sys.exit(main())
