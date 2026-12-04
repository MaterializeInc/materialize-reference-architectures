# Live search index

Keep a hybrid (keyword and vector) search index up to date with Materialize.
Materialize maintains each product's search document as a materialized view
over Postgres, sinks every change to Kafka, and Kafka Connect upserts it into
OpenSearch. [`perfect-embedding`](https://github.com/MaterializeInc/perfect-embedding)
re-embeds a document only when its text changed, so price, stock, and rating
changes reach the index without costing an embedding.

This is the companion to the
[Live search index](https://materialize.com/docs/fundamentals/architecture-patterns/search-index/)
page in the Materialize docs.

![Search page](ui-screenshot.png)

## Run it

You need Docker. The first build downloads a small embedding model
(about 70 MB), so no API key is needed.

```bash
docker compose up --build
```

Open <http://localhost:8080>. The Materialize Console is at
<http://localhost:6874>.

To embed with OpenAI instead of the local model, set `OPENAI_API_KEY`. The
pipeline and the search page both switch to `text-embedding-3-small` at 384
dimensions:

```bash
OPENAI_API_KEY=<your-key> docker compose up --build
```

## Try it

- **Search.** Try `gear for a cold night outdoors` in each mode. Vector and hybrid
  search rank the down sleeping bag first, while keyword search ranks
  whatever repeats the query's words. Tick **In stock**
  or set a max price to filter on live attributes.
- **Change an attribute.** Click **Sell out** or **Change price**. The toast
  shows how long the change took to become searchable. The embeddings counter
  does not move.
- **Change the text.** Click **Edit description**, then search for what you
  wrote. The counter goes up by one.
- **Change a joined table.** Click **Rename brand**. The brand is part of each
  product's embedded text, so every product of that brand is re-embedded, and
  no other product is.
- **Delete or add a product.** The document disappears from, or appears in,
  the index.
- **Watch the simulator.** It changes prices, stock, and reviews several times
  a second. Compare the row changes counter with the embeddings counter.

## How it works

```
Postgres ──CDC──► Materialize ──sink──► Kafka ──► Kafka Connect ──upsert──► OpenSearch ◄── search
   ▲          (product_search view)           (perfect-embedding)                     │
   └──────────────────────────────── edits from the search page ──────────────────────┘
```

| Path | What it does |
| --- | --- |
| `postgres/init.sql` | The store's tables: products, brands, categories, prices, inventory, and reviews. |
| `materialize/setup.sql` | Ingests Postgres, defines the `product_search` document, and sinks it to Kafka with `ENVELOPE DEBEZIUM`. |
| `opensearch/index.json` | The index mapping, with a 384-dimension `knn_vector` for `content_embedding`. |
| `opensearch/hybrid-pipeline.json` | The search pipeline that blends keyword and vector scores. |
| `connect/connector.json` | The OpenSearch sink connector, with `perfect-embedding` embedding the `content` column. |
| `connect/Dockerfile` | Kafka Connect with both plugins installed. |
| `embedder/` | A local embedding model behind the OpenAI embeddings API. |
| `app/setup.py` | Applies the SQL, creates the index, and registers the connector. |
| `app/simulator.py` | Changes prices, stock, and reviews. |
| `app/ui.py`, `app/static/index.html` | The search page. Searches OpenSearch and writes edits to Postgres. |

Useful endpoints while it runs:

```bash
psql postgres://materialize@localhost:6875/materialize -c 'SELECT * FROM product_search LIMIT 5'
curl localhost:8083/connectors/opensearch-product-search/status   # connector health
curl localhost:9200/products/_count                                 # documents in the index
curl localhost:8000/stats                                           # embeddings computed
```

## Adapt it

Copy this prompt into your coding agent to build the pattern for your own
systems:

```text
Keep a search index up to date with Materialize. Fetch
https://materialize.com/docs/markdown-docs/fundamentals/architecture-patterns/search-index/index.md
and follow it. Start by asking me which source systems I use, which search
index I use, and what a search document should contain.
```

## Clean up

```bash
docker compose down -v
```
