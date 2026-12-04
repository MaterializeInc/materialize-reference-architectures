# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

"""A project-tracking app under load, with a dashboard on port 8080.

Three things run in this process:

- Page-load workers, which open the workspace page as fast as they can. Each
  runs the same SQL against Postgres or Materialize, whichever the dashboard
  selects.
- A writer, which adds comments and moves tasks in Postgres, the system of
  record, and times each write.
- The dashboard, which shows page-load latency, throughput, the time Postgres
  spends on page loads, write latency, and how long a write takes to show up
  in Materialize.
"""

import json
import random
import statistics
import threading
import time
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from common import MZ_URL, PG_URL, connect

WORKSPACES = 50
MAX_WORKERS = 32
WRITES_PER_SECOND = 20
PAGE_QUERY = "SELECT * FROM workspace_overview WHERE workspace_id = %s ORDER BY project_id"

INDEX = Path(__file__).parent / "static" / "index.html"


def connect_mz():
    # Page loads read the index on the serving cluster.
    return connect(MZ_URL, options="-c cluster=serving")


class State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.backend = "postgres"
        self.workers = 8
        # (finished_at, backend, latency_ms) per page load, and per write.
        self.page_loads: deque[tuple[float, str, float]] = deque(maxlen=200_000)
        self.writes: deque[tuple[float, float]] = deque(maxlen=20_000)
        # (second, Postgres milliseconds spent on page loads in that second).
        self.pg_busy: deque[tuple[int, float]] = deque(maxlen=180)


STATE = State()


def page_worker(n: int) -> None:
    pg, mz = connect(PG_URL), connect_mz()
    while True:
        with STATE.lock:
            active, backend = n < STATE.workers, STATE.backend
        if not active:
            time.sleep(0.2)
            continue
        conn = pg if backend == "postgres" else mz
        start = time.perf_counter()
        try:
            conn.execute(PAGE_QUERY, (random.randint(1, WORKSPACES),)).fetchall()
        except Exception as e:  # Keep the load running through restarts.
            print(f"page load on {backend} failed: {e}", flush=True)
            time.sleep(1)
            pg, mz = connect(PG_URL), connect_mz()
            continue
        latency = (time.perf_counter() - start) * 1000
        with STATE.lock:
            STATE.page_loads.append((time.time(), backend, latency))


def write_comment(pg, task_id: int) -> None:
    pg.execute(
        "INSERT INTO comments (task_id, body) VALUES (%s, %s)",
        (task_id, f"Comment at {datetime.now():%H:%M:%S}"),
    )


def writer() -> None:
    pg = connect(PG_URL)
    while True:
        start = time.perf_counter()
        task_id = random.randint(1, 100_000)
        if random.random() < 0.7:
            write_comment(pg, task_id)
        else:
            pg.execute(
                "UPDATE tasks SET status = %s WHERE task_id = %s",
                (random.choice(["todo", "in_progress", "done"]), task_id),
            )
        elapsed = time.perf_counter() - start
        with STATE.lock:
            STATE.writes.append((time.time(), elapsed * 1000))
        time.sleep(max(0.0, 1 / WRITES_PER_SECOND - elapsed))


def pg_sampler() -> None:
    """Samples how long Postgres spent executing page loads each second."""
    pg = connect(PG_URL)
    query = """
        SELECT coalesce(sum(total_exec_time), 0) FROM pg_stat_statements
        WHERE query LIKE '%workspace_overview%' AND query NOT LIKE '%pg_stat_statements%'
    """
    last = pg.execute(query).fetchone()[0]
    while True:
        time.sleep(1)
        total = pg.execute(query).fetchone()[0]
        with STATE.lock:
            STATE.pg_busy.append((int(time.time()), total - last))
        last = total


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(len(values) * p))], 1)


def metrics(window: int = 120) -> dict[str, Any]:
    now = int(time.time())
    with STATE.lock:
        loads = [r for r in STATE.page_loads if r[0] >= now - window]
        writes = [r for r in STATE.writes if r[0] >= now - window]
        pg_busy = dict(STATE.pg_busy)
        backend, workers = STATE.backend, STATE.workers
    series = []
    for second in range(now - window, now):
        in_sec = [r for r in loads if int(r[0]) == second]
        w = [ms for t, ms in writes if int(t) == second]
        series.append(
            {
                "t": second,
                "loads_per_s": len(in_sec),
                "pg_p50": percentile([r[2] for r in in_sec if r[1] == "postgres"], 0.5),
                "mz_p50": percentile([r[2] for r in in_sec if r[1] == "materialize"], 0.5),
                "pg_busy_ms": round(pg_busy.get(second, 0), 1),
                "write_p50": percentile(w, 0.5),
            }
        )
    recent = [r for r in loads if r[0] >= now - 10]
    recent_writes = [ms for t, ms in writes if t >= now - 10]
    return {
        "backend": backend,
        "workers": workers,
        "series": series,
        "now": {
            "loads_per_s": round(len(recent) / 10, 1),
            "p50": percentile([r[2] for r in recent], 0.5),
            "p99": percentile([r[2] for r in recent], 0.99),
            "pg_busy_ms": round(statistics.mean([pg_busy.get(s, 0) for s in range(now - 10, now)]), 1),
            "write_p50": percentile(recent_writes, 0.5),
            "write_p99": percentile(recent_writes, 0.99),
        },
    }


def workspace_page(workspace_id: int) -> dict[str, Any]:
    """Loads one workspace page from the selected database, for display."""
    with STATE.lock:
        backend = STATE.backend
    conn = connect(PG_URL) if backend == "postgres" else connect_mz()
    with conn:
        cur = conn.execute(PAGE_QUERY, (workspace_id,))
        cols = [c.name for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    for r in rows:
        r["last_comment_at"] = r["last_comment_at"].isoformat()
    return {"backend": backend, "rows": rows}


def write_then_read() -> dict[str, Any]:
    """Comments in Postgres, then times how long until Materialize shows it."""
    task_id = random.randint(1, 100_000)
    sql = "SELECT comments FROM workspace_overview WHERE workspace_id = %s AND project_id = %s"
    with connect(PG_URL) as pg, connect_mz() as mz:
        key = pg.execute(
            "SELECT p.workspace_id, p.project_id FROM tasks t JOIN projects p USING (project_id)"
            " WHERE t.task_id = %s",
            (task_id,),
        ).fetchone()
        before = mz.execute(sql, key).fetchone()[0]
        write_comment(pg, task_id)
        start = time.perf_counter()
        after = before
        while after <= before and time.perf_counter() - start < 10:
            after = mz.execute(sql, key).fetchone()[0]
        elapsed = (time.perf_counter() - start) * 1000
    return {"task_id": task_id, "before": before, "after": after, "ms": round(elapsed, 1)}


class Handler(BaseHTTPRequestHandler):
    def send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, value: Any) -> None:
        self.send(200, json.dumps(value).encode(), "application/json")

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path == "/":
            self.send(200, INDEX.read_bytes(), "text/html")
        elif url.path == "/api/metrics":
            self.send_json(metrics())
        elif url.path == "/api/workspace":
            self.send_json(workspace_page(int(parse_qs(url.query).get("id", ["1"])[0])))
        else:
            self.send(404, b"not found", "text/plain")

    def do_POST(self) -> None:
        url = urlparse(self.path)
        params = parse_qs(url.query)
        if url.path == "/api/backend":
            backend = params.get("name", [""])[0]
            if backend not in ("postgres", "materialize"):
                self.send(400, b"unknown backend", "text/plain")
                return
            with STATE.lock:
                STATE.backend = backend
            self.send_json({"backend": backend})
        elif url.path == "/api/workers":
            n = max(1, min(MAX_WORKERS, int(params.get("n", ["8"])[0])))
            with STATE.lock:
                STATE.workers = n
            self.send_json({"workers": n})
        elif url.path == "/api/write-then-read":
            self.send_json(write_then_read())
        else:
            self.send(404, b"not found", "text/plain")

    def log_message(self, format: str, *args: Any) -> None:
        pass


if __name__ == "__main__":
    for n in range(MAX_WORKERS):
        threading.Thread(target=page_worker, args=(n,), daemon=True).start()
    threading.Thread(target=writer, daemon=True).start()
    threading.Thread(target=pg_sampler, daemon=True).start()
    print("Dashboard on http://localhost:8080", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
