# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

"""Simulates four microservices writing to their own databases, and serves a
dashboard that reads the business objects Materialize assembles from them."""

import base64
import json
import random
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from psycopg.rows import dict_row

from common import MCP_URL, MZ_URL, connect, service

STATIC = Path(__file__).parent / "static"
WRITES_PER_SECOND = 4
# The Emulator has no passwords, so an MCP token is the role name and a colon.
MCP_TOKEN = base64.b64encode(b"support_agent:").decode()

recent_writes: deque = deque(maxlen=12)
write_counts = {"accounts": 0, "orders": 0, "shipping": 0, "support": 0}
lock = threading.Lock()


def record(svc: str, what: str) -> None:
    with lock:
        write_counts[svc] += 1
        recent_writes.appendleft({"service": svc, "what": what, "at": time.time()})


def simulate() -> None:
    """Background traffic: each service changes its own data, unaware of the others."""
    dbs = {name: service(name) for name in write_counts}
    while True:
        time.sleep(1 / WRITES_PER_SECOND)
        customer = random.randint(1, 199)
        roll = random.random()
        try:
            if roll < 0.35:
                with dbs["orders"].transaction():
                    order_id = dbs["orders"].execute(
                        "INSERT INTO orders SELECT max(order_id) + 1, %s, 'placed', %s, now() "
                        "FROM orders RETURNING order_id",
                        (customer, random.randint(1000, 50000)),
                    ).fetchone()[0]
                dbs["shipping"].execute(
                    "INSERT INTO shipments VALUES (%s, %s, %s, 'in_transit', now())",
                    (order_id, order_id, random.choice(["UPS", "FedEx", "DHL"])),
                )
                record("orders", f"order {order_id} placed by customer {customer}")
            elif roll < 0.75:
                row = dbs["shipping"].execute(
                    "UPDATE shipments SET status = 'delivered', updated_at = now() "
                    "WHERE shipment_id = (SELECT shipment_id FROM shipments "
                    "WHERE status = 'in_transit' ORDER BY random() LIMIT 1) RETURNING order_id"
                ).fetchone()
                if row:
                    dbs["orders"].execute(
                        "UPDATE orders SET status = 'fulfilled' WHERE order_id = %s", row
                    )
                    record("shipping", f"order {row[0]} delivered")
            elif roll < 0.9:
                dbs["support"].execute(
                    "INSERT INTO tickets (customer_id, priority, status, subject) "
                    "VALUES (%s, 'normal', 'closed', 'Question about my account')",
                    (customer,),
                )
                record("support", f"ticket opened and closed for customer {customer}")
            else:
                tier = random.choice(["standard", "plus", "enterprise"])
                dbs["accounts"].execute(
                    "UPDATE customers SET tier = %s WHERE customer_id = %s", (tier, customer)
                )
                record("accounts", f"customer {customer} moved to {tier}")
        except Exception as e:  # keep simulating through transient errors
            print("simulator:", e)


def run(svc: str, sql: str, params=()) -> list[tuple]:
    """Runs one statement on a service database over a short-lived connection."""
    with service(svc) as conn:
        cur = conn.execute(sql, params)
        return cur.fetchall() if cur.description else []


def mz_customer(conn, customer_id: int) -> dict | None:
    return conn.execute(
        "SELECT * FROM objects.customers WHERE customer_id = %s", (customer_id,)
    ).fetchone()


def act(customer_id: int, action: str) -> dict:
    """Writes to one service, then times how long until the business object shows it."""
    with connect(MZ_URL, options="-c cluster=serving", row_factory=dict_row) as mz:
        return _act(mz, customer_id, action)


def _act(mz, customer_id: int, action: str) -> dict:
    fields = ("delayed_shipments", "open_tickets")
    before = mz_customer(mz, customer_id)
    orders = orders_of(customer_id)
    if action == "delay":
        rows = run(
            "shipping",
            "UPDATE shipments SET status = 'delayed', updated_at = now() WHERE shipment_id = "
            "(SELECT shipment_id FROM shipments WHERE order_id = ANY(%s) AND status <> 'delayed' "
            "ORDER BY status = 'in_transit' DESC, shipment_id DESC LIMIT 1) "
            "RETURNING order_id",
            (orders,),
        )
        if not rows:
            return {"ms": None, "before": {f: before[f] for f in fields}, "after": None}
        record("shipping", f"carrier reports order {rows[0][0]} delayed")
    elif action == "ticket":
        run(
            "support",
            "INSERT INTO tickets (customer_id, order_id, priority, status, subject) "
            "VALUES (%s, %s, 'high', 'open', 'My order is late')",
            (customer_id, max(orders, default=None)),
        )
        record("support", f"customer {customer_id} opened a ticket")
    else:
        # What an agent does after deciding: act in the systems of record.
        run(
            "shipping",
            "UPDATE shipments SET status = 'in_transit', updated_at = now() "
            "WHERE status = 'delayed' AND order_id = ANY(%s)",
            (orders,),
        )
        run(
            "support",
            "UPDATE tickets SET status = 'closed' WHERE customer_id = %s AND status = 'open'",
            (customer_id,),
        )
        record("support", f"agent expedited orders and closed tickets for customer {customer_id}")
    start = time.monotonic()
    while time.monotonic() - start < 15:
        now = mz_customer(mz, customer_id)
        if any(now[f] != before[f] for f in fields):
            return {"ms": round((time.monotonic() - start) * 1000),
                    "before": {f: before[f] for f in fields}, "after": {f: now[f] for f in fields}}
        time.sleep(0.02)
    return {"ms": None, "before": {f: before[f] for f in fields}, "after": None}


def orders_of(customer_id: int) -> list[int]:
    rows = run(
        "orders", "SELECT order_id FROM orders WHERE customer_id = %s", (customer_id,)
    )
    return [r[0] for r in rows]


def mcp(method: str, params: dict) -> dict:
    """One JSON-RPC call to the Materialize MCP server, as an agent makes it."""
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    req = urllib.request.Request(
        MCP_URL,
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Basic {MCP_TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return {"request": body, "response": json.loads(resp.read())}


def agent_view(customer_id: int) -> list[dict]:
    return [
        mcp("tools/call", {"name": "get_data_products", "arguments": {}}),
        mcp("tools/call", {"name": "query", "arguments": {
            "cluster": "serving",
            "sql_query": f"SELECT * FROM objects.customers WHERE customer_id = {customer_id}",
        }}),
    ]


def state() -> dict:
    with connect(MZ_URL, options="-c cluster=serving", row_factory=dict_row) as mz:
        attention = mz.execute(
            "SELECT * FROM objects.customers_needing_attention ORDER BY customer_id, order_id"
        ).fetchall()
    with lock:
        return {"attention": attention, "writes": list(recent_writes), "counts": dict(write_counts)}


def customer(customer_id: int) -> dict:
    with connect(MZ_URL, options="-c cluster=serving", row_factory=dict_row) as mz:
        obj = mz_customer(mz, customer_id)
        orders = mz.execute(
            "SELECT order_id, order_status, total_cents, carrier, shipment_status, open_tickets "
            "FROM objects.orders WHERE customer_id = %s ORDER BY order_id DESC LIMIT 5",
            (customer_id,),
        ).fetchall()
    return {"customer": obj, "orders": orders}


def encode(value):
    if isinstance(value, (datetime, Decimal)):
        return str(value)
    raise TypeError(type(value))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data) -> None:
        self.send(200, json.dumps(data, default=encode).encode(), "application/json")

    def do_GET(self) -> None:
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/":
                self.send(200, (STATIC / "index.html").read_bytes(), "text/html")
            elif url.path == "/api/state":
                self.send_json(state())
            elif url.path == "/api/customer":
                self.send_json(customer(int(q["id"])))
            elif url.path == "/api/agent":
                self.send_json(agent_view(int(q["id"])))
            else:
                self.send(404, b"not found", "text/plain")
        except Exception as e:
            self.send(500, str(e).encode(), "text/plain")

    def do_POST(self) -> None:
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/api/act" and q.get("action") in ("delay", "ticket", "resolve"):
                self.send_json(act(int(q["id"]), q["action"]))
            else:
                self.send(404, b"not found", "text/plain")
        except Exception as e:
            self.send(500, str(e).encode(), "text/plain")


if __name__ == "__main__":
    threading.Thread(target=simulate, daemon=True).start()
    print("Dashboard on http://localhost:8080")
    ThreadingHTTPServer(("", 8080), Handler).serve_forever()
