"""Superlinked SIE Serverless over its documented HTTP wire contract (same as the SDK, no SDK needed).

Every call goes through a disk cache (cache/sie.sqlite) keyed by model + a hash of the exact
request text, so nothing is sent twice and every number in the README can be recomputed
without an API key (T2P_OFFLINE=1, or simply no SIE_API_KEY). Call counts are logged to
cache/calls.log.
"""
import atexit, hashlib, json, os, sqlite3, threading, time
import numpy as np
import requests

BASE = os.environ.get("SIE_BASE_URL", "https://api.superlinked.com")
EMBED_MODEL = os.environ.get("T2P_EMBED_MODEL", "Snowflake/snowflake-arctic-embed-l-v2.0")
RERANK_MODEL = os.environ.get("T2P_RERANK_MODEL", "Qwen/Qwen3-Reranker-4B")
EXTRACT_MODEL = os.environ.get("T2P_EXTRACT_MODEL", "urchade/gliner_multi-v2.1")
CLASSIFY_MODEL = os.environ.get("T2P_CLASSIFY_MODEL", "knowledgator/gliclass-small-v1.0")
RERANK_INSTRUCTION = ("Given a bug report or feature ticket, return the source code that has to change to resolve it.")
CACHE_PATH = os.environ.get("T2P_CACHE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "sie.sqlite"))
MAXC = 2000  # characters sent per text; part of the cache key


class CacheMiss(RuntimeError):
    pass


class Client:
    def __init__(self, api_key=None, base=BASE):
        self.key, self.base = api_key or os.environ["SIE_API_KEY"], base.rstrip("/")
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                               "Accept": "application/json"})

    def post(self, path, body, tries=6):
        url = f"{self.base}{path}"
        for i in range(tries):
            r = self.s.post(url, json=body, timeout=180)
            if r.status_code in (202, 429, 503):  # cold model or rate limit: wait and retry
                time.sleep(min(2 ** i, 20)); continue
            r.raise_for_status()
            STATS["api_calls"] += 1
            return r.json()
        raise RuntimeError(f"SIE call kept failing: {url} ({r.status_code})")


class Offline:
    """Stands in for a client when there is no key: every answer must come from the cache."""
    offline = True

    def post(self, path, body, tries=0):
        raise CacheMiss(f"{path}: not in cache and no SIE_API_KEY (offline)")


def client():
    """A live client, or an offline stand-in that serves from cache/sie.sqlite only."""
    if os.environ.get("T2P_OFFLINE") == "1" or not os.environ.get("SIE_API_KEY"):
        return Offline()
    return Client()


def _q(model):
    return requests.utils.quote(model, safe="")


# ---------------------------------------------------------------- disk cache
STATS = {"api_calls": 0, "items_sent": 0, "cache_hits": 0}
_lock = threading.Lock()
_db = None


def _conn():
    global _db
    if _db is None:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        _db = sqlite3.connect(CACHE_PATH, check_same_thread=False)
        _db.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v BLOB)")
    return _db


def _key(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode("utf-8")); h.update(b"\x00")
    return h.hexdigest()


def _get(keys):
    with _lock:
        db = _conn(); out = {}
        for i in range(0, len(keys), 500):
            part = keys[i:i + 500]
            q = "SELECT k, v FROM kv WHERE k IN (%s)" % ",".join("?" * len(part))
            out.update(dict(db.execute(q, part).fetchall()))
        return out


def _put(pairs):
    with _lock:
        db = _conn()
        db.executemany("INSERT OR REPLACE INTO kv VALUES (?, ?)", pairs)
        db.commit()


def _log():
    if STATS["api_calls"] or STATS["cache_hits"]:
        try:
            with open(os.path.join(os.path.dirname(CACHE_PATH), "calls.log"), "a") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + json.dumps(STATS) + "\n")
        except OSError:
            pass


atexit.register(_log)


# ---------------------------------------------------------------- primitives
def embed(c, texts, is_query=False, batch=16, model=None):
    """Unit-normalised dense vectors, one row per text. Cached on disk."""
    model = model or EMBED_MODEL
    keys = [_key("enc", model, int(is_query), t[:MAXC]) for t in texts]
    have = _get(list(dict.fromkeys(keys)))
    STATS["cache_hits"] += sum(k in have for k in keys)
    todo = list(dict.fromkeys((k, t) for k, t in zip(keys, texts) if k not in have))
    if todo and (c is None or getattr(c, "offline", False)):
        raise CacheMiss(f"{len(todo)} embeddings not in cache and no SIE_API_KEY")
    for i in range(0, len(todo), batch):
        part = todo[i:i + batch]
        body = {"items": [{"text": t[:MAXC]} for _, t in part],
                "params": {"output_types": ["dense"], **({"is_query": True} if is_query else {})}}
        res = c.post(f"/v1/encode/{_q(model)}", body)
        STATS["items_sent"] += len(part)
        items = res["items"] if isinstance(res, dict) and "items" in res else res
        new = []
        for (k, _), it in zip(part, items):
            d = it["dense"]
            v = np.asarray(d["values"] if isinstance(d, dict) else d, dtype="float32")
            have[k] = v.tobytes(); new.append((k, have[k]))
        _put(new)
    m = np.vstack([np.frombuffer(have[k], dtype="float32") for k in keys]) if keys else np.zeros((0, 1), "float32")
    return m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-9, None)


def rerank(c, query, texts, instruction=None, model=None):
    """Scores aligned with the order of `texts`. Cached per (query, text) pair."""
    model = model or RERANK_MODEL
    instruction = RERANK_INSTRUCTION if instruction is None else instruction
    keys = [_key("score", model, instruction, query[:MAXC], t[:MAXC]) for t in texts]
    have = _get(keys)
    STATS["cache_hits"] += sum(k in have for k in keys)
    miss = [i for i, k in enumerate(keys) if k not in have]
    if miss and (c is None or getattr(c, "offline", False)):
        raise CacheMiss(f"{len(miss)} rerank scores not in cache and no SIE_API_KEY")
    if miss:
        body = {"query": {"text": query[:MAXC]},
                "items": [{"id": str(i), "text": texts[i][:MAXC]} for i in miss]}
        if instruction:
            body["instruction"] = instruction
        res = c.post(f"/v1/score/{_q(model)}", body)
        STATS["items_sent"] += len(miss)
        new = []
        for e in res["scores"]:
            i = int(e.get("item_id", e.get("id")))
            have[keys[i]] = json.dumps(float(e["score"])).encode(); new.append((keys[i], have[keys[i]]))
        _put(new)
    return [float(json.loads(have[k])) for k in keys]


def _extract_one(c, kind, model, text, labels):
    k = _key(kind, model, json.dumps(sorted(labels)), text[:MAXC])
    have = _get([k])
    if k in have:
        STATS["cache_hits"] += 1
        return json.loads(have[k])
    if (c is None or getattr(c, "offline", False)):
        raise CacheMiss(f"{kind} result not in cache and no SIE_API_KEY")
    res = c.post(f"/v1/extract/{_q(model)}", {"items": [{"text": text[:MAXC]}], "params": {"labels": list(labels)}})
    STATS["items_sent"] += 1
    item = (res.get("items") or [{}])[0]
    out = {"entities": item.get("entities", []), "classifications": item.get("classifications", [])}
    _put([(k, json.dumps(out).encode())])
    return out


def extract(c, text, labels, model=None):
    """Entities [{text, label, score, start, end}] from SIE extract (GLiNER family)."""
    return _extract_one(c, "extract", model or EXTRACT_MODEL, text, labels)["entities"]


def classify(c, text, labels, model=None):
    """[(label, score)] best first, from SIE extract with a GLiClass model."""
    cl = _extract_one(c, "classify", model or CLASSIFY_MODEL, text, labels)["classifications"]
    return sorted(((x["label"], float(x["score"])) for x in cl), key=lambda x: -x[1])
