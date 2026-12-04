# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A runnable reference architecture (companion to the Materialize docs page on keeping a search index up to date): Postgres CDC → Materialize `product_search` materialized view → Kafka sink (`ENVELOPE DEBEZIUM`, Avro, Redpanda schema registry) → Kafka Connect (perfect-embedding SMT + Aiven OpenSearch connector) → OpenSearch hybrid search. There is no test suite, linter config, or build step beyond Docker.

## Commands

Run these from this directory (`search-index/`).

```bash
docker compose up --build            # whole stack; search page on :8080, MZ console on :6874
OPENAI_API_KEY=... docker compose up --build   # embed with OpenAI instead of the local model
docker compose down -v               # full reset (required after changing SQL or the index mapping)
curl localhost:8083/connectors/opensearch-product-search/status   # connector and task state
curl localhost:8000/stats            # embeddings computed, split into pipeline and query
```

## Things that will bite you

- `setup.py` is idempotent but does not migrate. Changing `materialize/setup.sql` or `opensearch/index.json` needs `docker compose down -v`.
- The index must exist before the connector writes. The connector does not create the `knn_vector` mapping.
- The vector dimension (384) is declared in `opensearch/index.json` and `app/common.py`. The local model produces 384, and OpenAI is asked for 384 via `dimensions`.
- `connect/Dockerfile` strips Jackson `Module` service registrations from the worker classpath. Without that, the OpenSearch connector task fails with `... not a subtype`.
- `numeric` columns are cast to `float8` in the view, because the Avro sink encodes `numeric` as `bytes` (decimal).
- The embedder downloads its model at build time and runs with `HF_HUB_OFFLINE=1`.
