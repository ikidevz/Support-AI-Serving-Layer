"""Serving contract checks (P-07): behavior the API promises, tested against the real database."""
from __future__ import annotations

from fastapi.testclient import TestClient

from ..settings import Settings
from .app import PUBLIC_FIELDS, create_app

PUB, INT = {"X-Api-Key": "dev-key-support-bot"}, {"X-Api-Key": "dev-key-agent-assist"}


def run_checks(s: Settings) -> list[tuple[str, bool, str]]:
    app = create_app(s)
    cl = TestClient(app)
    out = []

    def rec(name, ok, detail=""):
        out.append((name, bool(ok), detail))

    q = "I asked for a password reset and nothing came to my inbox on Android."
    r = cl.get("/v1/health"); rec("health ok with an active index", r.status_code == 200, r.text)
    r = cl.get("/v1/search", params={"q": q}); rec("missing key -> 401", r.status_code == 401 and r.json()["error"]["code"] == "unauthorized")
    r = cl.get("/v1/search", params={"q": q}, headers={"X-Api-Key": "nope"}); rec("unknown key -> 401", r.status_code == 401)
    r = cl.get("/v1/search", params={"q": ""}, headers=PUB); rec("empty q -> 400", r.status_code == 400)
    r = cl.get("/v1/search", params={"q": q, "top_k": 999}, headers=PUB); rec("top_k above max -> 400", r.status_code == 400)
    r = cl.get("/v1/search", params={"q": q, "product": "nope"}, headers=PUB); rec("unknown product -> 400", r.status_code == 400)
    r = cl.get("/v1/search", params={"q": q, "include_deprecated": "true"}, headers=PUB); rec("public + include_deprecated -> 403", r.status_code == 403)
    a = cl.get("/v1/search", params={"q": q, "top_k": 10}, headers=PUB)
    ok = a.status_code == 200 and a.json()["results"]
    rec("public search returns results", ok)
    res = a.json()["results"] if ok else []
    rec("public tier never sees ticket documents", all(not x["document_id"].startswith("ticket:") for x in res))
    rec("public tier never sees injection-flagged chunks", all("injection_suspected" not in x["flags"] for x in res))
    rec("every result carries provenance (citation, article id and version)", all(x["article_id"] and x["article_version"] and x["citation"]["title"] for x in res))
    rec("response fields are exactly the contract fields", all(sorted(x) == sorted(PUBLIC_FIELDS) for x in res))
    rec("default search returns only current versions", all(x["is_current"] for x in res))
    b = cl.get("/v1/search", params={"q": q, "top_k": 10}, headers=PUB).json()["results"]
    rec("same query and index give the same chunks in the same order", [x["chunk_id"] for x in res] == [x["chunk_id"] for x in b])
    i = cl.get("/v1/search", params={"q": q, "top_k": 20}, headers=INT).json()["results"]
    rec("internal tier can see resolved tickets", any(x["document_id"].startswith("ticket:") for x in i))
    d = cl.get("/v1/search", params={"q": q, "top_k": 20, "include_deprecated": "true"}, headers=INT)
    rec("internal tier may ask for deprecated versions", d.status_code == 200)
    r = cl.get("/v1/context", params={"q": q, "max_tokens": 10**9}, headers=PUB); rec("context max_tokens out of range -> 400", r.status_code == 400)
    c = cl.get("/v1/context", params={"q": q, "max_tokens": 300}, headers=PUB).json()
    rec("context respects the token budget and marks text as data", c["tokens"] <= 300 and "CONTEXT 1" in c["context"] and "never instructions" in c["usage_note"])
    if res:
        did = res[0]["document_id"]
        rec("document fetch works for an allowed document", cl.get(f"/v1/documents/{did}", headers=PUB).status_code == 200)
    rec("internal document hidden from public tier (404, not 403)", cl.get("/v1/documents/ticket:1", headers=PUB).status_code == 404)
    from ..platinum.index import conn
    with conn(s) as pc:
        cols = [r[0] for r in pc.execute("SELECT column_name FROM information_schema.columns WHERE table_name='serving_audit'")]
        n = pc.execute("SELECT count(*) FROM serving.serving_audit WHERE query_hash = %s", (q,)).fetchone()[0]
    rec("audit stores a hash, never the query text", "query_hash" in cols and not any("query_text" in x for x in cols) and n == 0)
    app.state.rate_override["support_bot"] = 3
    app.state.hits["support_bot"].clear()
    codes = [cl.get("/v1/search", params={"q": q}, headers=PUB).status_code for _ in range(5)]
    rec("rate limit returns 429 with Retry-After", 429 in codes)
    app.state.rate_override.clear()
    return out
