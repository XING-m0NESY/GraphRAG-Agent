"""Interface tests for all GraphRAG-Agent API endpoints."""
import json
import time
import sys
import httpx

BASE = "http://localhost:8080/api/v1"
H = {"Authorization": "Bearer dev-api-key"}
RESULTS = []


def check(label: str, r: httpx.Response, expected: int = 200) -> bool:
    ok = r.status_code == expected
    symbol = "PASS" if ok else "FAIL"
    try:
        code = r.json().get("code", "?")
    except Exception:
        code = "?"
    print(f"[{symbol}] [{r.status_code}] {label}  (code={code})")
    RESULTS.append((label, ok))
    return ok


def main():
    print("=" * 60)
    print("GraphRAG-Agent API 接口测试")
    print("=" * 60)

    # ─── 系统接口 ──────────────────────────────────────────────
    r = httpx.get(f"{BASE}/system/health", headers=H, timeout=10)
    check("GET /system/health", r)
    if r.status_code == 200:
        data = r.json().get("data", {})
        print(f"      status={data.get('status')} uptime={data.get('uptime_seconds')}s")

    r = httpx.get(f"{BASE}/system/supported-formats", headers=H, timeout=10)
    check("GET /system/supported-formats", r)
    if r.status_code == 200:
        fmts = [f["extension"] for f in r.json()["data"]["formats"]]
        print(f"      formats: {fmts}")

    # ─── 文档管理 ──────────────────────────────────────────────
    r = httpx.get(f"{BASE}/documents", headers=H, timeout=10)
    check("GET /documents (empty)", r)

    # Upload text file
    content = b"OpenAI and Anthropic signed a 200 million USD AI safety agreement in 2024. Sam Altman is the CEO of OpenAI. Dario Amodei founded Anthropic and serves as CEO."
    files = {"file": ("test.txt", content, "text/plain")}
    data = {"display_name": "test.txt", "tags": '["test", "ai"]'}
    r = httpx.post(f"{BASE}/documents/upload", files=files, data=data, headers=H, timeout=10)
    check("POST /documents/upload (txt)", r)
    file_id = r.json().get("data", {}).get("file_id") if r.status_code == 200 else None
    print(f"      file_id: {file_id}")

    # Upload unsupported format
    bad_files = {"file": ("bad.xlsx", b"data", "application/octet-stream")}
    r = httpx.post(f"{BASE}/documents/upload", files=bad_files, headers=H, timeout=10)
    ok = r.status_code == 200 and r.json().get("code") == 422
    symbol = "PASS" if ok else "FAIL"
    print(f"[{symbol}] POST /documents/upload (bad format → 422)  code={r.json().get('code')}")
    RESULTS.append(("POST /documents/upload (bad format)", ok))

    # Get file detail
    if file_id:
        r = httpx.get(f"{BASE}/documents/{file_id}", headers=H, timeout=10)
        check(f"GET /documents/{file_id}", r)

    r = httpx.get(f"{BASE}/documents", headers=H, timeout=10)
    check("GET /documents (with data)", r)

    # 404 case
    r = httpx.get(f"{BASE}/documents/f_notexist", headers=H, timeout=10)
    check("GET /documents/f_notexist → 404", r, expected=404)

    # ─── 索引流水线 ────────────────────────────────────────────
    job_id = None
    kg_id = None
    if file_id:
        payload = {"file_id": file_id, "options": {"kg_name": "TestKG", "language": "ch"}}
        r = httpx.post(f"{BASE}/index/jobs", json=payload, headers=H, timeout=10)
        check("POST /index/jobs", r)
        if r.status_code == 200:
            job_id = r.json()["data"]["job_id"]
            print(f"      job_id: {job_id}")

    # Poll job status (wait up to 30s for txt processing)
    if job_id:
        for _ in range(15):
            time.sleep(2)
            r = httpx.get(f"{BASE}/index/jobs/{job_id}", headers=H, timeout=10)
            if r.status_code == 200:
                jdata = r.json()["data"]
                state = jdata.get("state")
                pct = jdata.get("progress", {}).get("percent", 0)
                print(f"      job state={state} {pct}%")
                if state in ("done", "failed"):
                    if state == "done":
                        kg_id = jdata.get("kg_id")
                        print(f"      kg_id: {kg_id}")
                    else:
                        err = jdata.get("error", {})
                        print(f"      error: {err}")
                    break

        r = httpx.get(f"{BASE}/index/jobs/{job_id}", headers=H, timeout=10)
        check("GET /index/jobs/{job_id}", r)

    r = httpx.get(f"{BASE}/index/jobs", headers=H, timeout=10)
    check("GET /index/jobs", r)

    # ─── 知识图谱 ──────────────────────────────────────────────
    r = httpx.get(f"{BASE}/kg", headers=H, timeout=10)
    check("GET /kg", r)
    if r.status_code == 200:
        print(f"      total KGs: {r.json()['data']['total']}")

    if kg_id:
        r = httpx.get(f"{BASE}/kg/{kg_id}/summary", headers=H, timeout=10)
        check(f"GET /kg/{kg_id}/summary", r)
        if r.status_code == 200:
            d = r.json()["data"]
            print(f"      nodes={d.get('node_count')} edges={d.get('edge_count')}")

        r = httpx.get(f"{BASE}/kg/{kg_id}/nodes", headers=H, timeout=10)
        check(f"GET /kg/{kg_id}/nodes", r)
        node_id = None
        if r.status_code == 200:
            items = r.json()["data"]["items"]
            print(f"      total nodes: {r.json()['data']['total']}")
            if items:
                node_id = items[0]["node_id"]
                print(f"      first node: {node_id}")

        r = httpx.get(f"{BASE}/kg/{kg_id}/edges", headers=H, timeout=10)
        check(f"GET /kg/{kg_id}/edges", r)
        if r.status_code == 200:
            print(f"      total edges: {r.json()['data']['total']}")

        r = httpx.get(f"{BASE}/kg/{kg_id}/search", params={"q": "OpenAI"}, headers=H, timeout=10)
        check(f"GET /kg/{kg_id}/search?q=OpenAI", r)
        if r.status_code == 200:
            print(f"      matched: {r.json()['data']['matched_count']}")

        if node_id:
            r = httpx.get(f"{BASE}/kg/{kg_id}/nodes/{node_id}/relations", headers=H, timeout=10)
            check(f"GET /kg/{kg_id}/nodes/{node_id}/relations", r)

        # Path query (using first two nodes if available)
        if r.status_code == 200:
            all_nodes_r = httpx.get(f"{BASE}/kg/{kg_id}/nodes", params={"page_size": 10}, headers=H, timeout=10)
            if all_nodes_r.status_code == 200:
                all_nodes = all_nodes_r.json()["data"]["items"]
                if len(all_nodes) >= 2:
                    n1 = all_nodes[0]["node_id"]
                    n2 = all_nodes[-1]["node_id"]
                    r = httpx.get(f"{BASE}/kg/{kg_id}/path", params={"from_node": n1, "to_node": n2}, headers=H, timeout=10)
                    check(f"GET /kg/{kg_id}/path", r)

        r = httpx.get(f"{BASE}/kg/{kg_id}/source/page_0000", headers=H, timeout=10)
        check(f"GET /kg/{kg_id}/source/page_0000", r)

    # ─── 问答接口 ──────────────────────────────────────────────
    r = httpx.get(f"{BASE}/qa/sessions", headers=H, timeout=10)
    check("GET /qa/sessions", r)

    session_id = None
    if kg_id:
        payload = {"kg_id": kg_id, "session_name": "Test Session"}
        r = httpx.post(f"{BASE}/qa/sessions", json=payload, headers=H, timeout=10)
        check("POST /qa/sessions", r)
        if r.status_code == 200:
            session_id = r.json()["data"]["session_id"]
            print(f"      session_id: {session_id}")

    if session_id:
        r = httpx.get(f"{BASE}/qa/sessions/{session_id}/turns", headers=H, timeout=10)
        check(f"GET /qa/sessions/{session_id}/turns", r)

        r = httpx.get(f"{BASE}/qa/sessions", headers=H, timeout=10)
        check("GET /qa/sessions (with data)", r)

        # Note: Skip actual ask test since it requires DEEPSEEK_API_KEY
        print("      [SKIP] POST /qa/sessions/{session_id}/ask — requires DEEPSEEK_API_KEY")

        # Delete session
        r = httpx.delete(f"{BASE}/qa/sessions/{session_id}", headers=H, timeout=10)
        check(f"DELETE /qa/sessions/{session_id}", r)

    # ─── 结果汇总 ──────────────────────────────────────────────
    print()
    print("=" * 60)
    passed = sum(1 for _, ok in RESULTS if ok)
    total = len(RESULTS)
    print(f"接口测试结果：{passed}/{total} 通过")
    failed = [(label, ok) for label, ok in RESULTS if not ok]
    if failed:
        print("失败项：")
        for label, _ in failed:
            print(f"  ✗ {label}")
    else:
        print("全部通过！")
    print("=" * 60)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
