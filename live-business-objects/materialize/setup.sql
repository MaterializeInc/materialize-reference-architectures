-- Copyright Materialize, Inc. and contributors. All rights reserved.
--
-- Use of this software is governed by the Business Source License
-- included in the LICENSE file at the root of this repository.
--
-- As of the Change Date specified in that file, in accordance with
-- the Business Source License, use of this software will be governed
-- by the Apache License, Version 2.0.

-- NOTE: app/setup_mz.py splits this file on semicolons, so don't put one
-- inside a string literal, including the COMMENT ON text below.

-- Ingestion and serving run on separate clusters, so agent and app reads
-- never compete with CDC.
CREATE CLUSTER IF NOT EXISTS ingest (SIZE = '100cc');
CREATE CLUSTER IF NOT EXISTS serving (SIZE = '100cc');

CREATE SECRET IF NOT EXISTS pg_password AS 'postgres';

-- One connection, source, and schema per service database.
CREATE SCHEMA IF NOT EXISTS accounts;
CREATE CONNECTION IF NOT EXISTS accounts.pg TO POSTGRES (
    HOST 'postgres', PORT 5432, USER 'postgres',
    PASSWORD SECRET pg_password, DATABASE 'accounts'
);
CREATE SOURCE IF NOT EXISTS accounts.cdc IN CLUSTER ingest
    FROM POSTGRES CONNECTION accounts.pg (PUBLICATION 'mz_source');
CREATE TABLE IF NOT EXISTS accounts.customers
    FROM SOURCE accounts.cdc (REFERENCE public.customers);

CREATE SCHEMA IF NOT EXISTS orders;
CREATE CONNECTION IF NOT EXISTS orders.pg TO POSTGRES (
    HOST 'postgres', PORT 5432, USER 'postgres',
    PASSWORD SECRET pg_password, DATABASE 'orders'
);
CREATE SOURCE IF NOT EXISTS orders.cdc IN CLUSTER ingest
    FROM POSTGRES CONNECTION orders.pg (PUBLICATION 'mz_source');
CREATE TABLE IF NOT EXISTS orders.orders
    FROM SOURCE orders.cdc (REFERENCE public.orders);

CREATE SCHEMA IF NOT EXISTS shipping;
CREATE CONNECTION IF NOT EXISTS shipping.pg TO POSTGRES (
    HOST 'postgres', PORT 5432, USER 'postgres',
    PASSWORD SECRET pg_password, DATABASE 'shipping'
);
CREATE SOURCE IF NOT EXISTS shipping.cdc IN CLUSTER ingest
    FROM POSTGRES CONNECTION shipping.pg (PUBLICATION 'mz_source');
CREATE TABLE IF NOT EXISTS shipping.shipments
    FROM SOURCE shipping.cdc (REFERENCE public.shipments);

CREATE SCHEMA IF NOT EXISTS support;
CREATE CONNECTION IF NOT EXISTS support.pg TO POSTGRES (
    HOST 'postgres', PORT 5432, USER 'postgres',
    PASSWORD SECRET pg_password, DATABASE 'support'
);
CREATE SOURCE IF NOT EXISTS support.cdc IN CLUSTER ingest
    FROM POSTGRES CONNECTION support.pg (PUBLICATION 'mz_source');
CREATE TABLE IF NOT EXISTS support.tickets
    FROM SOURCE support.cdc (REFERENCE public.tickets);

-- Business objects. Each is a view over the services, indexed on the
-- serving cluster so reads are lookups on results kept current.
CREATE SCHEMA IF NOT EXISTS objects;

CREATE VIEW IF NOT EXISTS objects.orders AS
SELECT o.order_id,
       o.customer_id,
       c.name AS customer_name,
       o.status AS order_status,
       o.total_cents,
       o.placed_at,
       s.carrier,
       s.status AS shipment_status,
       s.updated_at AS shipment_updated_at,
       t.open_tickets
FROM orders.orders o
JOIN accounts.customers c USING (customer_id)
LEFT JOIN shipping.shipments s USING (order_id)
LEFT JOIN (
    SELECT order_id, count(*) AS open_tickets
    FROM support.tickets
    WHERE status = 'open'
    GROUP BY order_id
) t USING (order_id);

CREATE VIEW IF NOT EXISTS objects.customers AS
SELECT c.customer_id,
       c.name,
       c.email,
       c.tier,
       coalesce(o.lifetime_orders, 0) AS lifetime_orders,
       coalesce(o.lifetime_value_cents, 0) AS lifetime_value_cents,
       coalesce(o.open_orders, 0) AS open_orders,
       coalesce(o.delayed_shipments, 0) AS delayed_shipments,
       coalesce(t.open_tickets, 0) AS open_tickets,
       t.last_ticket_at
FROM accounts.customers c
LEFT JOIN (
    SELECT o.customer_id,
           count(*) AS lifetime_orders,
           sum(o.total_cents) AS lifetime_value_cents,
           count(*) FILTER (WHERE o.status <> 'fulfilled') AS open_orders,
           count(*) FILTER (WHERE s.status = 'delayed') AS delayed_shipments
    FROM orders.orders o
    LEFT JOIN shipping.shipments s USING (order_id)
    GROUP BY o.customer_id
) o USING (customer_id)
LEFT JOIN (
    SELECT customer_id,
           count(*) FILTER (WHERE status = 'open') AS open_tickets,
           max(opened_at) AS last_ticket_at
    FROM support.tickets
    GROUP BY customer_id
) t USING (customer_id);

-- A business object composed from two others, with no new source.
CREATE VIEW IF NOT EXISTS objects.customers_needing_attention AS
SELECT c.customer_id,
       c.name,
       c.tier,
       o.order_id,
       o.carrier,
       o.open_tickets
FROM objects.customers c
JOIN objects.orders o USING (customer_id)
WHERE o.shipment_status = 'delayed'
  AND o.open_tickets > 0;

CREATE INDEX IF NOT EXISTS orders_order_id_idx
    IN CLUSTER serving ON objects.orders (order_id);
CREATE INDEX IF NOT EXISTS customers_customer_id_idx
    IN CLUSTER serving ON objects.customers (customer_id);
CREATE INDEX IF NOT EXISTS customers_needing_attention_customer_id_idx
    IN CLUSTER serving ON objects.customers_needing_attention (customer_id);

-- Comments are the contract agents read through the MCP server.
COMMENT ON VIEW objects.customers IS
    'One row per customer, assembled from the accounts, orders, shipping, and support services. Look up a customer by customer_id before acting on their account.';
COMMENT ON COLUMN objects.customers.delayed_shipments IS
    'Shipments for this customer that the carrier reports as delayed.';
COMMENT ON COLUMN objects.customers.open_tickets IS
    'Support tickets for this customer that are not yet closed.';
COMMENT ON COLUMN objects.customers.lifetime_value_cents IS
    'Sum of all order totals for this customer, in cents.';
COMMENT ON VIEW objects.orders IS
    'One row per order, with its customer, shipment status, and open support tickets. Look up an order by order_id.';
COMMENT ON VIEW objects.customers_needing_attention IS
    'Customers with a delayed shipment and an open support ticket about the same order. Start here to decide whom to contact first.';

-- The relationship registry: how the business objects join. Agents query it
-- before writing their own joins. See the ontology table pattern in the docs.
CREATE TABLE IF NOT EXISTS objects.relationships (
    table_name         text   NOT NULL,
    columns            text[] NOT NULL,
    referenced_table   text   NOT NULL,
    referenced_columns text[] NOT NULL
);
COMMENT ON TABLE objects.relationships IS
    'Join relationships between business objects. Each row says that columns in table_name reference referenced_columns in referenced_table. Query this table before joining business objects, and use the keys as written.';
CREATE INDEX IF NOT EXISTS relationships_table_name_idx
    IN CLUSTER serving ON objects.relationships (table_name);
DELETE FROM objects.relationships;
INSERT INTO objects.relationships VALUES
    ('objects.orders', ARRAY['customer_id'], 'objects.customers', ARRAY['customer_id']),
    ('objects.customers_needing_attention', ARRAY['customer_id'], 'objects.customers', ARRAY['customer_id']),
    ('objects.customers_needing_attention', ARRAY['order_id'], 'objects.orders', ARRAY['order_id']);

-- A least-privilege role for agents that connect with an MCP token.
-- app/setup_mz.py skips CREATE ROLE when the role already exists.
CREATE ROLE support_agent;
GRANT USAGE ON CLUSTER serving TO support_agent;
GRANT USAGE ON SCHEMA objects TO support_agent;
GRANT SELECT ON ALL TABLES IN SCHEMA objects TO support_agent;
ALTER ROLE support_agent SET cluster TO serving;
ALTER ROLE support_agent SET search_path TO objects;
ALTER ROLE support_agent SET restrict_to_user_objects = true
