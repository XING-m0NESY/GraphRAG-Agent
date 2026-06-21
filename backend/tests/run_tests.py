"""Run all API tests."""
import httpx
import time
import sys

BASE = "http://localhost:8080/api/v1"
H = {"Authorization": "Bearer dev-api-key"}
KG_ID = "kg_test_mock_001"
PASS_LIST = []
FAIL_LIST = []


def ck(label, r, exp=200, chk_code=True):
    ok = r.status_code == exp
    if ok and chk_code:
        try:
            c = r.json().get("code", -1)
            if c != 0:
                ok = False
        except Exception:
            pass
    sym = "PASS" if ok else "FAIL"
    try:
        bc = r.json().get("code", "?")
    except Exception:
        bc = "?"
    print(f"[{sym}] [{r.status_code}] {label} (code={bc})")
    if ok:
        PASS_LIST.append(label)
    else:
        FAIL_LIST.append(label)
    return ok


def main():
    print("=" * 65)
    print("GraphRAG-Agent Backend API 完整接口测试")
    print("=" * 65)

    # 系统
    ck("GET /system/health", httpx.get(f"{BASE}/system/health", headers=H))
    ck("GET /system/supported-formats", httpx.get(f"{BASE}/system/supported-formats", headers=H))

    # 文档
    ck("GET /documents (list)", httpx.get(f"{BASE}/documents", headers=H))

    files = {"file": ("demo.txt", b"AI safety text for testing KG pipeline.", "text/plain")}
    r = httpx.post(f"{BASE}/documents/upload", files=files, data={"display_name": "demo.txt"}, headers=H)
    ck("POST /documents/upload (txt)", r)
    fid = r.json()["data"]["file_id"] if r.status_code == 200 else None

    batch_files = [
        ("files", ("a.txt", b"text content one", "text/plain")),
        ("files", ("b.txt", b"text content two", "text/plain")),
    ]
    r2 = httpx.post(f"{BASE}/documents/upload/batch", files=batch_files, headers=H)
    ck("POST /documents/upload/batch", r2)

    bad_r = httpx.post(
        f"{BASE}/documents/upload",
        files={"file": ("x.xlsx", b"x", "application/octet-stream")},
        headers=H,
    )
    ok422 = bad_r.status_code == 200 and bad_r.json().get("code") == 422
    sym = "PASS" if ok422 else "FAIL"
    bc = bad_r.json().get("code", "?")
    print(f"[{sym}] [200] POST /documents/upload (bad format 422) (code={bc})")
    if ok422:
        PASS_LIST.append("POST /documents/upload bad fmt")
    else:
        FAIL_LIST.append("POST /documents/upload bad fmt")

    if fid:
        ck(f"GET /documents/{{fid}}", httpx.get(f"{BASE}/documents/{fid}", headers=H))
    ck("GET /documents/notexist 404", httpx.get(f"{BASE}/documents/f_notexist", headers=H), exp=404, chk_code=False)

    # 索引
    jid = None
    if fid:
        r = httpx.post(f"{BASE}/index/jobs", json={"file_id": fid, "options": {"kg_name": "DemoKG"}}, headers=H)
        ck("POST /index/jobs", r)
        jid = r.json()["data"]["job_id"] if r.status_code == 200 else None

    ck("GET /index/jobs (list)", httpx.get(f"{BASE}/index/jobs", headers=H))
    if jid:
        ck("GET /index/jobs/{jid}", httpx.get(f"{BASE}/index/jobs/{jid}", headers=H))
        ck("DELETE /index/jobs/{jid}", httpx.delete(f"{BASE}/index/jobs/{jid}", headers=H))

    if fid:
        ck("DELETE /documents/{fid}", httpx.delete(f"{BASE}/documents/{fid}", headers=H))

    # KG
    ck("GET /kg (list)", httpx.get(f"{BASE}/kg", headers=H))
    ck(f"GET /kg/{KG_ID}/summary", httpx.get(f"{BASE}/kg/{KG_ID}/summary", headers=H))

    r = httpx.get(f"{BASE}/kg/{KG_ID}/nodes", headers=H)
    ck(f"GET /kg/{KG_ID}/nodes", r)
    nid = None
    if r.status_code == 200:
        items = r.json()["data"]["items"]
        print(f"      node count: {len(items)}")
        if items:
            nid = items[0]["node_id"]

    ck(f"GET /kg/{KG_ID}/edges", httpx.get(f"{BASE}/kg/{KG_ID}/edges", headers=H))
    ck(f"GET /kg/{KG_ID}/search?q=OpenAI", httpx.get(f"{BASE}/kg/{KG_ID}/search", params={"q": "OpenAI"}, headers=H))

    if nid:
        ck(f"GET /kg/{KG_ID}/nodes/{nid}/relations", httpx.get(f"{BASE}/kg/{KG_ID}/nodes/{nid}/relations", headers=H))

    ck(
        f"GET /kg/{KG_ID}/path (openai->san_francisco)",
        httpx.get(f"{BASE}/kg/{KG_ID}/path", params={"from_node": "openai", "to_node": "san_francisco"}, headers=H),
    )
    ck(f"GET /kg/{KG_ID}/source/page_0000", httpx.get(f"{BASE}/kg/{KG_ID}/source/page_0000", headers=H))

    # QA
    ck("GET /qa/sessions (list)", httpx.get(f"{BASE}/qa/sessions", headers=H))

    r = httpx.post(f"{BASE}/qa/sessions", json={"kg_id": KG_ID, "session_name": "TestSess"}, headers=H)
    ck("POST /qa/sessions", r)
    sid = r.json()["data"]["session_id"] if r.status_code == 200 else None

    if sid:
        ck(f"GET /qa/sessions/{{sid}}/turns", httpx.get(f"{BASE}/qa/sessions/{sid}/turns", headers=H))
        ck("GET /qa/sessions?kg_id=...", httpx.get(f"{BASE}/qa/sessions", params={"kg_id": KG_ID}, headers=H))
        ck(f"DELETE /qa/sessions/{{sid}}", httpx.delete(f"{BASE}/qa/sessions/{sid}", headers=H))

    # Delete KG
    ck(f"DELETE /kg/{KG_ID}", httpx.delete(f"{BASE}/kg/{KG_ID}", headers=H))

    print()
    print("=" * 65)
    total = len(PASS_LIST) + len(FAIL_LIST)
    print(f"接口测试结果: {len(PASS_LIST)}/{total} 通过")
    if FAIL_LIST:
        print("失败项:")
        for f in FAIL_LIST:
            print(f"  FAIL {f}")
    else:
        print("全部通过!")
    print("=" * 65)
    return 0 if not FAIL_LIST else 1


if __name__ == "__main__":
    sys.exit(main())
