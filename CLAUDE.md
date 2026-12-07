# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A collection of runnable Materialize reference architectures, each a companion to a page in the Materialize docs. Every architecture is a self-contained top-level directory with its own `README.md`, `docker-compose.yml`, source, and `CLAUDE.md`. Architectures share no code; run Docker commands from inside the architecture's directory.

- `proactive-agents/`: Postgres CDC → Materialize → Kafka sink → agent that writes fixes back to Postgres. See `proactive-agents/CLAUDE.md`.
- `search-index/`: Postgres CDC → Materialize → Kafka sink → Kafka Connect (perfect-embedding, OpenSearch connector) → OpenSearch hybrid search. See `search-index/CLAUDE.md`.
- `query-offload/`: Postgres CDC → Materialize index serving an app's page-load query, with a dashboard that switches reads between Postgres and Materialize. See `query-offload/CLAUDE.md`.

## Conventions

- A new architecture gets its own top-level directory, must start with `docker compose up --build` using only Docker, and needs a row in the root `README.md` table.
- Every source file carries the Materialize BSL copyright header.
