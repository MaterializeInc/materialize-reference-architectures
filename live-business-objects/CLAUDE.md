# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A runnable reference architecture (companion to the Materialize docs page on live business objects for context layers): four microservice databases flow through Postgres CDC into Materialize, which keeps business objects fresh and serves them to an agent through the MCP server. There is no test suite, linter config, or build step beyond Docker.

## Commands

Run these from this directory (`live-business-objects/`).

```bash
docker compose up --build            # whole stack; dashboard on :8080, MZ console on :6874, MCP on :6876
docker compose logs -f app           # simulator errors, if any
docker compose down -v               # full reset (required after changing SQL; see below)
psql postgres://materialize@localhost:6875/materialize    # query Materialize
psql postgres://postgres:postgres@localhost:5432/orders   # query one service database
```

The app can also run on the host against the compose-exposed ports: `app/common.py` defaults to `localhost` URLs. Stop the container first (`docker compose stop app`, then `cd app && python app.py`).

## Architecture

- **`postgres/init.sql`** creates one database per service (`accounts`, `orders`, `shipping`, `support`) on one Postgres server, each with its own `mz_source` publication. Seed data is arranged so 10 customers start in `customers_needing_attention`: a shipment is `delayed` when `order_id % 40 = 0` and a ticket is open when `order_id % 200 = 0`. Tables need `REPLICA IDENTITY FULL` and a matching `CREATE TABLE ... FROM SOURCE` in `setup.sql`.
- **`materialize/setup.sql`** has one connection, source, and schema per service, then the business objects as views in the `objects` schema, indexed on the `serving` cluster. `customers_needing_attention` is built only from `objects.customers` and `objects.orders`, to show composition. The MCP server lists indexed views with their `COMMENT ON` text as data products. `objects.relationships` follows the docs' ontology table pattern and is read through the MCP `query` tool.
- **`app/setup_mz.py`** splits the SQL naively: drops lines starting with `--`, then splits on `;`. Don't put semicolons inside string literals, including `COMMENT ON` text. Statements use `IF NOT EXISTS` where Materialize supports it, and the script ignores "already exists" errors for `CREATE ROLE`. Editing a definition has no effect until `docker compose down -v`.
- **`app/app.py`** runs the simulator thread (each service writes only to its own database), the actions behind the dashboard buttons (write to a service, then poll `objects.customers` until it changes), the MCP JSON-RPC calls as `support_agent`, and a stdlib `http.server`. The Emulator has no passwords, so the MCP token is `base64("support_agent:")`.

## Conventions

- Every source file carries the Materialize BSL copyright header; keep it on new files.
- Dependencies are pinned in `app/requirements.txt`.
- Writes go to the service databases, never to Materialize. The agent acts in the systems of record and observes the result through the business objects.
