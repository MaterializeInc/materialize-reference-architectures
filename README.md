# Materialize reference architectures

Runnable reference architectures for common patterns built on
[Materialize](https://materialize.com). Each one is a self-contained example
you can start on your laptop with a single command, then read, change, and
adapt to your own systems.

Every architecture is a companion to a page in the Materialize docs under
[Architecture patterns](https://materialize.com/docs/fundamentals/architecture-patterns/).
The docs explain the pattern and the reasoning behind it; the code here shows
it working end to end.

## Architectures

| Architecture | What it shows | Docs |
| --- | --- | --- |
| [Live business objects](live-business-objects/) | Materialize assembles customer and order business objects from four microservice databases with Postgres CDC, composes them into a list of customers needing attention, and serves them to an agent through the MCP server. The agent acts in the services and sees the result in about two seconds. | [Live business objects for context layers](https://materialize.com/docs/fundamentals/architecture-patterns/live-business-objects/) |
| [Proactive agents](proactive-agents/) | Materialize detects shipment exceptions from Postgres CDC, sinks them to Kafka, and triggers an agent that reads fresh context from Materialize and writes a fix back to Postgres. | [Proactive agents](https://materialize.com/docs/fundamentals/architecture-patterns/proactive-agents/) |
| [Live search index](search-index/) | Materialize maintains product search documents from Postgres CDC and sinks changes to Kafka. Kafka Connect re-embeds only changed text and upserts into OpenSearch for hybrid search. | [Live search index](https://materialize.com/docs/fundamentals/architecture-patterns/search-index/) |
| [Query offload](query-offload/) | Materialize keeps an expensive page-load query current with Postgres CDC and serves it from an index, so the reads leave the primary. The dashboard switches page loads between Postgres and Materialize under load. | [Query offload](https://materialize.com/docs/fundamentals/architecture-patterns/query-offload/) |

## How to use this repository

Each architecture lives in its own directory with its own README,
`docker-compose.yml`, and source. They don't share code or infrastructure, so
you can run any one of them on its own.

1. **Install Docker.** Every architecture runs Materialize and its
   dependencies (Postgres, Kafka, and so on) in Docker Compose. Nothing else
   needs to be installed on your machine.
2. **Pick an architecture** from the table above and change into its
   directory:

   ```bash
   cd proactive-agents
   ```

3. **Start it.**

   ```bash
   docker compose up --build
   ```

   The architecture's README lists the URLs to open (dashboards, the
   Materialize Console) and things to try once it's running.
4. **Explore.** Connect to Materialize with any Postgres client to see the
   views that drive the pattern:

   ```bash
   psql postgres://materialize@localhost:6875/materialize
   ```

5. **Clean up** when you're done. This removes containers and volumes:

   ```bash
   docker compose down -v
   ```

The architectures use the same local ports (for example, Materialize on
`6875`), so run one at a time.

## Adapt one to your systems

Each architecture's README ends with a prompt you can paste into a coding
agent. The prompt points the agent at the matching docs page, which is
written to be followed step by step, so it can build the same pattern against
your own sources and business logic.

## Contributing a new architecture

Add a new top-level directory that:

- Starts with `docker compose up --build` and needs nothing but Docker.
- Has a README that links to its docs page and covers how to run it, what to
  try, how it works, and how to clean up.
- Carries the Materialize BSL copyright header on every source file.

Then add a row to the table above. Each architecture ships with its docs page
in the same change: see the
[reference architecture guide](https://github.com/MaterializeInc/materialize/blob/main/doc/user/content/fundamentals/architecture-patterns/AGENTS.md)
for the page, the diagram, the agent prompt, and how to link the two pull
requests.
