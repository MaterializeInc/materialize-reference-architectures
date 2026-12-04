# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A runnable reference architecture (companion to the Materialize docs page on query offload): a project-tracking app's workspace page query moves from Postgres to an index in Materialize, kept current by Postgres CDC. There is no test suite, linter config, or build step beyond Docker.

## Commands

Run these from this directory (`query-offload/`).

```bash
docker compose up --build            # whole stack; dashboard on :8080, MZ console on :6874
docker compose logs -f app           # page-load errors, if any
docker compose down -v               # full reset (required after changing SQL; see below)
psql postgres://materialize@localhost:6875/materialize   # query Materialize
psql postgres://postgres:postgres@localhost:5432/tracker  # query Postgres
```

The app can also run on the host against the compose-exposed ports: `app/common.py` defaults to `localhost` URLs. Stop the container first (`docker compose stop app`, then `cd app && python app.py`).

## Architecture

- **`postgres/init.sql`** seeds 50 workspaces, 500 projects, 100k tasks, and 1.5M comments, and defines `workspace_overview`. Tables replicated to Materialize need `REPLICA IDENTITY FULL`, membership in the `mz_source` publication, and a matching `CREATE TABLE ... FROM SOURCE app_db` in `setup.sql`.
- **`materialize/setup.sql`** must define `workspace_overview` identically to `init.sql`: the app sends the same SQL to both databases, and the dashboard's comparison depends on it. The view uses `CROSS JOIN LATERAL` so Postgres evaluates it per project with its indexes; Materialize decorrelates it. The source runs on the `ingest` cluster and the index on `serving`, and the app connects with `cluster=serving`.
- **`app/setup_mz.py`** splits the SQL naively: drops lines starting with `--`, then splits on `;`. Don't put semicolons inside string literals in `setup.sql`. Statements use `IF NOT EXISTS`, so editing a definition has no effect until `docker compose down -v`.
- **`app/app.py`** runs everything in one process: `MAX_WORKERS` page-load threads (the dashboard slider activates the first N), a writer at `WRITES_PER_SECOND`, a sampler that reads `pg_stat_statements` for the time Postgres spends on `workspace_overview` queries, and a stdlib `http.server` for the dashboard. Postgres is limited to 2 CPUs in `docker-compose.yml` so page loads visibly compete with writes.

## Conventions

- Every source file carries the Materialize BSL copyright header; keep it on new files.
- Dependencies are pinned in `app/requirements.txt`.
