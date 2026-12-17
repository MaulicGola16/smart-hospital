"""RAG over Azure AI Search (hybrid: BM25 + vector) with section-level citations. Falls back to a local
keyword index when AI Search is not configured (unit tests / offline)."""
import glob
import os
import re
import time

import httpx

from common.config import env
from common.logging import event
from common.metrics import L, rag_empty, rag_latency, rag_queries
from common.telemetry import tracer

from . import llm

SEARCH = (env("SEARCH_ENDPOINT") or "").rstrip("/")
KEY = env("SEARCH_KEY")
INDEX = env("SEARCH_INDEX", "hospital-kb")
KB_DIR = env("KB_DIR", os.path.join(os.path.dirname(__file__), "..", "kb"))
API = "2024-07-01"
_local: list = []


def chunks():
    out = []
    for path in sorted(glob.glob(os.path.join(KB_DIR, "*.md"))):
        name = os.path.basename(path)
        if name.upper() == "SOURCES.MD":
            continue
        text = open(path, encoding="utf-8").read()
        title = (re.search(r"^#\s+(.+)$", text, re.M) or [None, name])[1]
        parts = re.split(r"^(##+\s+.+)$", text, flags=re.M)
        current = "Overview"
        buf = parts[0]
        sections = []
        for p in parts[1:]:
            if p.startswith("##"):
                if buf.strip():
                    sections.append((current, buf))
                current, buf = p.lstrip("# ").strip(), ""
            else:
                buf += p
        if buf.strip():
            sections.append((current, buf))
        for i, (sec, body) in enumerate(sections):
            body = body.strip()[:3000]
            anchor = re.sub(r"[^a-z0-9]+", "-", sec.lower()).strip("-")
            out.append({"id": re.sub(r"[^A-Za-z0-9_-]", "_", f"{name}-{i}"), "source": f"{name}#{anchor}",
                        "title": title, "section": sec, "content": body})
    return out


def _h():
    return {"api-key": KEY, "content-type": "application/json"}


def ensure_index(dims=1536):
    schema = {"name": INDEX, "fields": [
        {"name": "id", "type": "Edm.String", "key": True},
        {"name": "source", "type": "Edm.String", "filterable": True, "retrievable": True},
        {"name": "title", "type": "Edm.String", "searchable": True},
        {"name": "section", "type": "Edm.String", "searchable": True},
        {"name": "content", "type": "Edm.String", "searchable": True},
        {"name": "vector", "type": "Collection(Edm.Single)", "searchable": True, "dimensions": dims,
         "vectorSearchProfile": "vp"}],
        "vectorSearch": {"algorithms": [{"name": "hnsw", "kind": "hnsw"}],
                         "profiles": [{"name": "vp", "algorithm": "hnsw"}]}}
    r = httpx.put(f"{SEARCH}/indexes/{INDEX}?api-version={API}", headers=_h(), json=schema, timeout=30)
    if r.status_code >= 300:
        raise RuntimeError(f"index create failed {r.status_code}: {r.text[:200]}")


def ingest() -> dict:
    docs = chunks()
    if not SEARCH or not KEY:
        _local[:] = docs
        return {"indexed": len(docs), "backend": "local"}
    use_vec = llm.configured()
    dims = 1536
    if use_vec:
        vecs = llm.embed([f"{d['title']} - {d['section']}\n{d['content']}" for d in docs])
        dims = len(vecs[0])
        for d, v in zip(docs, vecs):
            d["vector"] = v
    ensure_index(dims)
    body = {"value": [{"@search.action": "mergeOrUpload", **d} for d in docs]}
    r = httpx.post(f"{SEARCH}/indexes/{INDEX}/docs/index?api-version={API}", headers=_h(), json=body, timeout=60)
    r.raise_for_status()
    return {"indexed": len(docs), "backend": "azure-ai-search", "vectors": use_vec}


def retrieve(query: str, k: int = 4) -> list[dict]:
    t0 = time.perf_counter()
    with tracer.start_as_current_span("rag.retrieve", attributes={"index": INDEX, "k": k}) as span:
        rag_queries.labels(**L(index=INDEX)).inc()
        hits = []
        try:
            if SEARCH and KEY:
                body = {"search": query, "top": k, "select": "source,title,section,content"}
                if llm.configured():
                    body["vectorQueries"] = [{"kind": "vector", "vector": llm.embed([query])[0], "fields": "vector", "k": k}]
                r = httpx.post(f"{SEARCH}/indexes/{INDEX}/docs/search?api-version={API}", headers=_h(), json=body,
                               timeout=10)
                r.raise_for_status()
                hits = [{"source": h["source"], "section": h["section"], "content": h["content"][:1200],
                         "score": h.get("@search.score")} for h in r.json().get("value", [])]
            else:
                if not _local:
                    _local[:] = chunks()
                words = set(re.findall(r"[a-z]{3,}", query.lower()))
                scored = sorted(((len(words & set(re.findall(r"[a-z]{3,}", (d["section"] + " " + d["content"]).lower()))), d)
                                 for d in _local), key=lambda x: -x[0])
                hits = [{"source": d["source"], "section": d["section"], "content": d["content"][:1200], "score": s}
                        for s, d in scored[:k] if s > 0]
        except Exception as e:
            event("rag.error", level=40, error_code="DEP_UNAVAILABLE", exception=type(e).__name__)
        span.set_attribute("hits", len(hits))
        span.set_attribute("latency_ms", round((time.perf_counter() - t0) * 1000))
        rag_latency.labels(**L(index=INDEX)).observe(time.perf_counter() - t0)
        if not hits:
            rag_empty.labels(**L(index=INDEX)).inc()
        return hits
