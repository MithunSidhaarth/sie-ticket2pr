"""Superlinked SIE Serverless over its documented HTTP wire contract (same as the SDK, no SDK needed).
Models are configurable by env var. Needs SIE_API_KEY."""
import os, time
import numpy as np
import requests

BASE = os.environ.get("SIE_BASE_URL", "https://api.superlinked.com")
EMBED_MODEL = os.environ.get("T2P_EMBED_MODEL", "Snowflake/snowflake-arctic-embed-l-v2.0")
RERANK_MODEL = os.environ.get("T2P_RERANK_MODEL", "Qwen/Qwen3-Reranker-4B")
RERANK_INSTRUCTION = ("Given a bug report or feature ticket, return the source code that has to change to resolve it.")

class Client:
    def __init__(self, api_key=None, base=BASE):
        self.key, self.base = api_key or os.environ["SIE_API_KEY"], base.rstrip("/")
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                               "Accept": "application/json"})
        self.units = 0

    def post(self, path, body, tries=6):
        url = f"{self.base}{path}"
        for i in range(tries):
            r = self.s.post(url, json=body, timeout=180)
            if r.status_code in (202, 429, 503):  # cold model or rate limit: wait and retry
                time.sleep(min(2 ** i, 20)); continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError(f"SIE call kept failing: {url} ({r.status_code})")

def client():
    return Client()

def _q(model):
    return requests.utils.quote(model, safe="")

_CACHE = {}

def embed(c, texts, is_query=False, batch=16):
    """Embeddings are cached per process so each document is embedded once."""
    todo = [t for t in dict.fromkeys(texts) if (t, is_query) not in _CACHE]
    for i in range(0, len(todo), batch):
        part = todo[i:i + batch]
        body = {"items": [{"text": t[:2000]} for t in part],
                "params": {"output_types": ["dense"], **({"is_query": True} if is_query else {})}}
        res = c.post(f"/v1/encode/{_q(EMBED_MODEL)}", body)
        items = res["items"] if isinstance(res, dict) and "items" in res else res
        for t, it in zip(part, items):
            d = it["dense"]
            _CACHE[(t, is_query)] = np.asarray(d["values"] if isinstance(d, dict) else d, dtype="float32")
    m = np.vstack([_CACHE[(t, is_query)] for t in texts])
    return m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-9, None)

def _embed_old(c, texts, is_query=False, batch=16):
    out = []
    for i in range(0, len(texts), batch):
        body = {"items": [{"text": t[:2000]} for t in texts[i:i + batch]],
                "params": {"output_types": ["dense"], **({"is_query": True} if is_query else {})}}
        res = c.post(f"/v1/encode/{_q(EMBED_MODEL)}", body)
        items = res["items"] if isinstance(res, dict) and "items" in res else res
        out.extend(np.asarray(it["dense"]["values"] if isinstance(it["dense"], dict) else it["dense"], dtype="float32") for it in items)
    m = np.vstack(out)
    return m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-9, None)

def rerank(c, query, texts):
    """Scores aligned with the order of `texts`."""
    body = {"query": {"text": query[:2000]},
            "items": [{"id": str(i), "text": t[:2000]} for i, t in enumerate(texts)],
            "instruction": RERANK_INSTRUCTION}
    res = c.post(f"/v1/score/{_q(RERANK_MODEL)}", body)
    scores = [0.0] * len(texts)
    for e in res["scores"]:
        scores[int(e.get("item_id", e.get("id")))] = float(e["score"])
    return scores
