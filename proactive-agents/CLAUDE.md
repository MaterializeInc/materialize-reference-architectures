# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A runnable reference architecture (companion to the Materialize docs page on proactive agents): Materialize detects shipment exceptions from Postgres CDC, sinks them to Kafka (Redpanda), and an agent consumes them, reads context back from Materialize, and writes a fix to Postgres. There is no test suite, linter config, or build step beyond Docker.

## Commands

Run these from this directory (`proactive-agents/`).

```bash
docker compose up --build            # whole stack; dashboard on :8080, MZ console on :6874
ANTHROPIC_API_KEY=... docker compose up --build   # agent decides with Claude instead of rules
docker compose logs -f agent         # watch actions and tombstones
docker compose down -v               # full reset (required after changing SQL; see below)
psql postgres://materialize@localhost:6875/materialize   # query Materialize
psql postgres://postgres:postgres@localhost:5432/logistics  # query Postgres
```

Python services can also run on the host against the compose-exposed ports: `app/common.py` defaults to `localhost` URLs and Kafka on `localhost:19092` (the external listener). Stop the matching container first (e.g. `docker compose stop agent`, then `cd app && python agent.py`) so two consumers don't share the `exception-agent` group.

## Architecture

```
Postgres ──CDC──► Materialize ──sink──► Kafka ──► agent ──write──► Postgres
                       ▲                            │
                       └── read context AS OF <materialize-timestamp>
```

The loop closes through the system of record: the agent never tells Materialize anything directly. It updates `shipments` in Postgres, CDC propagates the change, the row drops out of `shipment_exceptions`, and the upsert sink emits a tombstone that the agent logs as "resolved".

Startup order (enforced by `docker-compose.yml`): `postgres`/`kafka`/`materialized` healthy → one-shot `setup` runs `app/setup_mz.py` → `simulator`, `agent`, `ui` start. All four app services share one image built from `app/`.

Key design points that span files:

- **`materialize/setup.sql`** defines everything in Materialize: Postgres source → `carrier_health` and `shipment_context` views (context the agent reads, indexed on `shipment_id`) → `shipment_exceptions` materialized view → Kafka sink with `ENVELOPE UPSERT` keyed on `(shipment_id, exception_type)`.
  - `shipment_exceptions` is intentionally narrow (only the key columns) because the sink emits on any column change; context lives in `shipment_context`. The `SELECT DISTINCT` wrapper exists so Materialize can prove key uniqueness for the upsert sink.
  - `missed_scan` uses a temporal filter (`mz_now() >= last_scan_at + 90s`), so it fires with no upstream write.
- **`app/setup_mz.py`** splits the SQL naively: drops lines starting with `--`, then splits on `;`. Don't put semicolons inside string literals or trailing `--` comments with semicolons in `setup.sql`. Statements use `IF NOT EXISTS`, so editing an existing view/sink definition has no effect until the stack is reset with `docker compose down -v`.
- **`app/agent.py`** reads the `materialize-timestamp` Kafka header and queries `shipment_context` joined to `shipment_exceptions` with `AS OF <ts>`, which guarantees the context is no older than the event and skips exceptions already resolved. If Materialize has compacted `<ts>` (SQLSTATE `22000`, for example after the agent was paused), it rereads without `AS OF`, since every servable timestamp is then later than the event (important because offsets are committed manually after acting, so crashes replay events). The allowed actions per exception type live in `ACTIONS`; the LLM path constrains output to that enum via a JSON-schema `output_config`, and any LLM failure falls back to `decide_with_rules`. Adding an exception type means touching `setup.sql` (the MV), `ACTIONS`, `decide_with_rules`, the `updates` map in `act()`, and `simulator.inject_exception`.
- **`postgres/init.sql`** is the system of record. Tables replicated to Materialize need `REPLICA IDENTITY FULL` and membership in the `mz_source` publication, plus a matching `CREATE TABLE ... FROM SOURCE ops` in `setup.sql`. `agent_control` (the pause switch) is deliberately not replicated; the agent and UI read it from Postgres directly. Pausing keeps the Kafka consumer polling (paused partitions) so it isn't evicted from the group.
- **`app/ui.py`** is a stdlib `http.server`: reads stats/exceptions/actions from Materialize, writes (inject exception, pause/resume) to Postgres, reusing `simulator.inject_exception`. Reaction time is `agent_actions.created_at - trigger_mz_ts/1000` (Materialize timestamps are epoch milliseconds). Frontend is the single file `app/static/index.html`.

## Conventions

- Every source file carries the Materialize BSL copyright header; keep it on new files.
- `MODEL` in `app/agent.py` sets the Claude model; dependencies are pinned in `app/requirements.txt`.
