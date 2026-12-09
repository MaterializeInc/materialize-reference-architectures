# Live business objects with Materialize

A reference architecture for turning data siloed across microservices into
business objects that agents and apps can read. Four services (accounts,
orders, shipping, support) each write to their own Postgres database.
Materialize ingests all four with change data capture and keeps a `customers`
business object, an `orders` business object, and a
`customers_needing_attention` object composed from both, fresh as the services
change. An agent reads them through the Materialize MCP server.

Read the full walkthrough in the docs:
[Live business objects for context layers](https://materialize.com/docs/fundamentals/architecture-patterns/live-business-objects/).

## Run it

Requires Docker. From the repository root:

```bash
cd live-business-objects
docker compose up --build
```

Open the dashboard at <http://localhost:8080>. A simulator writes to the four
service databases a few times per second.

![The dashboard: service writes, customers needing attention, the customer business object, and what an agent sees through the MCP server](ui-screenshot.png)

## Try it

- **Watch a customer change.** Load a customer, then click **Delay a
  shipment** (a write to the shipping database) or **Open a ticket** (a write
  to the support database). The dashboard times how long until the customer
  business object in Materialize shows the change.
- **Act as the agent.** Pick a customer from **Customers needing attention**
  and click **Resolve as the agent**. The app writes to the shipping and
  support databases, the systems of record, and the customer drops out of the
  list once Materialize sees the change.
- **See what an agent sees.** Click **Call the MCP server**. The app calls the
  `get_data_products` and `query` tools as the `support_agent` role, the same
  calls an MCP client makes.
- **Connect your own agent.** Point an MCP client at
  `http://localhost:6876/api/mcp/agent` with the header
  `Authorization: Basic <token>`, where the token is
  `printf 'support_agent:' | base64`. Ask it which customers need attention.
  The Emulator doesn't enforce privileges, so this role's restrictions apply in
  Cloud and Self-Managed, not locally.
- **Query Materialize.** `psql postgres://materialize@localhost:6875/materialize`,
  then `SELECT * FROM objects.customers WHERE customer_id = 30;` or
  `SELECT * FROM objects.relationships;`. The Materialize Console is at
  <http://localhost:6874>.

## How it works

```
accounts DB ──┐
orders DB   ──┤ CDC ──► Materialize ──► objects.customers ──┐
shipping DB ──┤                      └► objects.orders ─────┴► customers_needing_attention
support DB  ──┘                                                 │
       ▲                                                        ▼
       └──────── agent acts in the services ◄──── MCP server / SQL
```

| Path | What it does |
| --- | --- |
| `postgres/init.sql` | One database per service, with sample customers, orders, shipments, and tickets. |
| `materialize/setup.sql` | One source per service database, the business objects in the `objects` schema, their indexes, comments, the relationship registry, and the `support_agent` role. |
| `app/app.py` | The service simulator, the actions, the MCP calls, and the dashboard API. |
| `app/static/index.html` | The dashboard. |

## Adapt it

Copy this prompt into your coding agent to build business objects over your
own services:

```text
Build live business objects for my agents with Materialize. Fetch
https://materialize.com/docs/markdown-docs/fundamentals/architecture-patterns/live-business-objects/index.md
and follow it. Start by asking me which services and databases hold the data
behind the business object my agents need most.
```

## Clean up

```bash
docker compose down -v
```
