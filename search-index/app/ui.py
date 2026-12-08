# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

"""Serves a search page on port 8080.

Searches go to OpenSearch. Edits go to Postgres, the system of record, and
reach the index only through Materialize, Kafka, and Kafka Connect. After an
edit, the UI polls the index and reports how long the change took to land.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from common import (
    ALIAS,
    EMBEDDER_URL,
    INDEX,
    OPENAI_API_KEY,
    OPENSEARCH_URL,
    PG_URL,
    connect,
    embed,
    http,
)

PAGE = Path(__file__).parent / "static" / "index.html"
LOCK = threading.Lock()
PG = connect(PG_URL)
FIELDS = ["product_id", "name", "brand", "category", "price", "units", "in_stock",
          "rating", "review_count", "content"]


def search(q: str, mode: str, in_stock: bool, max_price: float | None) -> list[dict]:
    filters: list[dict] = []
    if in_stock:
        filters.append({"term": {"in_stock": True}})
    if max_price is not None:
        filters.append({"range": {"price": {"lte": max_price}}})
    keyword = {"bool": {"must": [{"multi_match": {"query": q, "fields": ["name^2", "content"]}}],
                        "filter": filters}}
    if not q:
        body: dict[str, Any] = {"query": {"bool": {"filter": filters}},
                                "sort": [{"product_id": "asc"}]}
        path = f"{OPENSEARCH_URL}/{ALIAS}/_search"
        body.update({"size": 50, "_source": FIELDS})
        hits = http("POST", path, body)["hits"]["hits"]
        return [{**h["_source"], "score": None} for h in hits]
    if mode == "keyword":
        body, path = {"query": keyword}, f"{OPENSEARCH_URL}/{ALIAS}/_search"
    else:
        vector = {"knn": {"content_embedding": {
            "vector": embed(q), "k": 10, "filter": {"bool": {"filter": filters}}}}}
        if mode == "vector":
            body, path = {"query": vector}, f"{OPENSEARCH_URL}/{ALIAS}/_search"
        else:
            body = {"query": {"hybrid": {"queries": [keyword, vector]}}}
            path = f"{OPENSEARCH_URL}/{ALIAS}/_search?search_pipeline=hybrid"
    body.update({"size": 10, "_source": FIELDS})
    hits = http("POST", path, body)["hits"]["hits"]
    return [{**h["_source"], "score": h.get("_score")} for h in hits]


def stats() -> dict[str, Any]:
    count = http("GET", f"{OPENSEARCH_URL}/{INDEX}/_count")["count"]
    with LOCK:
        changes = PG.execute(
            "SELECT coalesce(sum(n_tup_ins + n_tup_upd + n_tup_del), 0)"
            " FROM pg_stat_user_tables"
        ).fetchone()[0]
    out = {"documents": count, "source_changes": int(changes), "embeddings": None}
    if not OPENAI_API_KEY:
        out["embeddings"] = http("GET", f"{EMBEDDER_URL}/stats").get("pipeline", 0)
    return out


def edit(action: str, params: dict[str, str]) -> dict[str, Any]:
    """Writes one change to Postgres and returns what to wait for in the index."""
    pid = int(params.get("product_id", "0"))
    with LOCK:
        if action == "sell_out":
            changed = PG.execute(
                "UPDATE inventory SET units = 0 WHERE product_id = %s AND units <> 0",
                (pid,)).rowcount
            return {"product_id": pid, "field": "in_stock", "value": False, "changed": changed}
        if action == "restock":
            changed = PG.execute(
                "UPDATE inventory SET units = units + 20 WHERE product_id = %s", (pid,)).rowcount
            return {"product_id": pid, "field": "in_stock", "value": True, "changed": changed}
        if action == "price":
            price = round(float(params["price"]), 2)
            changed = PG.execute(
                "UPDATE prices SET price = %s WHERE product_id = %s AND price <> %s",
                (price, pid, price)).rowcount
            return {"product_id": pid, "field": "price", "value": price, "changed": changed}
        if action == "describe":
            text = params["description"]
            changed = PG.execute(
                "UPDATE products SET description = %s"
                " WHERE product_id = %s AND description <> %s", (text, pid, text)).rowcount
            return {"product_id": pid, "field": "content", "contains": text, "changed": changed}
        if action == "rename_brand":
            name = params["name"]
            changed = PG.execute(
                "UPDATE brands SET name = %s WHERE name <> %s AND brand_id ="
                " (SELECT brand_id FROM products WHERE product_id = %s)",
                (name, name, pid)).rowcount
            return {"product_id": pid, "field": "brand", "value": name, "changed": changed}
        if action == "delete":
            changed = PG.execute("DELETE FROM products WHERE product_id = %s", (pid,)).rowcount
            return {"product_id": pid, "deleted": True, "changed": changed}
        if action == "add":
            row = PG.execute(
                "INSERT INTO products (brand_id, category_id, name, description)"
                " VALUES (%s, %s, %s, %s) RETURNING product_id",
                (int(params["brand_id"]), int(params["category_id"]),
                 params["name"], params["description"])).fetchone()
            new_id = row[0]
            PG.execute("INSERT INTO prices VALUES (%s, %s)", (new_id, float(params["price"])))
            PG.execute("INSERT INTO inventory VALUES (%s, 'east', 10)", (new_id,))
            return {"product_id": new_id, "field": "product_id", "value": new_id, "changed": 1}
    raise ValueError(action)


def find(product_id: int) -> dict[str, Any] | None:
    """Finds a document with a search, which sees only refreshed writes.

    A GET by ID would also see writes that searches cannot see yet.
    """
    hits = http("POST", f"{OPENSEARCH_URL}/{INDEX}/_search", {
        "query": {"term": {"product_id": product_id}},
        "seq_no_primary_term": True,
    })["hits"]["hits"]
    return hits[0] if hits else None


def seq_no(product_id: int) -> int:
    """Returns the document's sequence number, or -1 if it does not exist."""
    hit = find(product_id)
    return hit["_seq_no"] if hit else -1


def landed(expect: dict[str, Any], before: int) -> bool:
    hit = find(expect["product_id"])
    if expect.get("deleted"):
        return hit is None
    # Require a write after the edit, so a document that already held the
    # expected value does not count as landed.
    if hit is None or hit["_seq_no"] <= before:
        return False
    source = hit["_source"]
    if "contains" in expect:
        return expect["contains"] in source.get("content", "")
    return source.get(expect["field"]) == expect["value"]


def wait_until_landed(expect: dict[str, Any], before: int, start: float) -> float | None:
    while time.monotonic() - start < 30:
        if landed(expect, before):
            return round((time.monotonic() - start) * 1000)
        time.sleep(0.02)
    return None


class Handler(BaseHTTPRequestHandler):
    def send(self, status: int, body: Any, content_type: str = "application/json") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            self.send(200, PAGE.read_bytes(), "text/html")
        elif url.path == "/api/search":
            max_price = float(q["max_price"]) if q.get("max_price") else None
            self.send(200, search(q.get("q", ""), q.get("mode", "hybrid"),
                                  q.get("in_stock") == "true", max_price))
        elif url.path == "/api/stats":
            self.send(200, stats())
        elif url.path == "/api/options":
            with LOCK:
                brands = PG.execute("SELECT brand_id, name FROM brands ORDER BY 1").fetchall()
                cats = PG.execute("SELECT category_id, name FROM categories ORDER BY 1").fetchall()
            self.send(200, {"brands": brands, "categories": cats})
        else:
            self.send(404, {"error": "not found"})

    def do_POST(self) -> None:
        url = urlparse(self.path)
        params = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        pid = int(params.get("product_id") or 0)
        before = seq_no(pid) if pid else -1
        start = time.monotonic()
        try:
            expect = edit(url.path.removeprefix("/api/"), params)
        except Exception as e:  # bad input or a rejected write
            self.send(400, {"error": str(e)})
            return
        # A write that changed nothing produces no change in Materialize and
        # no new write to the index, so there is nothing to wait for.
        ms = wait_until_landed(expect, before, start) if expect["changed"] else None
        self.send(200, {**expect, "ms": ms})

    def log_message(self, format: str, *args: Any) -> None:
        pass


if __name__ == "__main__":
    print("UI on http://localhost:8080", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
