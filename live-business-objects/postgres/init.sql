-- Copyright Materialize, Inc. and contributors. All rights reserved.
--
-- Use of this software is governed by the Business Source License
-- included in the LICENSE file at the root of this repository.
--
-- As of the Change Date specified in that file, in accordance with
-- the Business Source License, use of this software will be governed
-- by the Apache License, Version 2.0.

-- Four microservices, each with its own database. They share one Postgres
-- server here only to keep the example small; Materialize connects to each
-- database separately, as it would to four servers.

CREATE DATABASE accounts;
CREATE DATABASE orders;
CREATE DATABASE shipping;
CREATE DATABASE support;

-- Accounts service: who the customer is.
\c accounts
CREATE TABLE customers (
    customer_id int PRIMARY KEY,
    name        text NOT NULL,
    email       text NOT NULL,
    tier        text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE customers REPLICA IDENTITY FULL;
INSERT INTO customers (customer_id, name, email, tier)
SELECT i,
       'Customer ' || i,
       'customer' || i || '@example.com',
       (ARRAY['standard', 'standard', 'standard', 'plus', 'enterprise'])[1 + i % 5]
FROM generate_series(1, 200) AS i;
CREATE PUBLICATION mz_source FOR ALL TABLES;

-- Orders service: what the customer bought.
\c orders
CREATE TABLE orders (
    order_id    int PRIMARY KEY,
    customer_id int NOT NULL,
    status      text NOT NULL,
    total_cents int NOT NULL,
    placed_at   timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE orders REPLICA IDENTITY FULL;
INSERT INTO orders (order_id, customer_id, status, total_cents, placed_at)
SELECT i,
       1 + (i * 7919) % 199,
       CASE WHEN i % 4 = 0 THEN 'placed' ELSE 'fulfilled' END,
       1000 + (i * 1373) % 50000,
       now() - (i % 90) * interval '1 day'
FROM generate_series(1, 2000) AS i;
CREATE PUBLICATION mz_source FOR ALL TABLES;

-- Shipping service: where each order is.
\c shipping
CREATE TABLE shipments (
    shipment_id int PRIMARY KEY,
    order_id    int NOT NULL,
    carrier     text NOT NULL,
    status      text NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE shipments REPLICA IDENTITY FULL;
INSERT INTO shipments (shipment_id, order_id, carrier, status)
SELECT i,
       i,
       (ARRAY['UPS', 'FedEx', 'DHL'])[1 + i % 3],
       CASE
           WHEN i % 40 = 0 THEN 'delayed'
           WHEN i % 4 = 0 THEN 'in_transit'
           ELSE 'delivered'
       END
FROM generate_series(1, 2000) AS i;
CREATE PUBLICATION mz_source FOR ALL TABLES;

-- Support service: what the customer has told us.
\c support
CREATE SEQUENCE tickets_ticket_id_seq START 10000;
CREATE TABLE tickets (
    ticket_id   int PRIMARY KEY DEFAULT nextval('tickets_ticket_id_seq'),
    customer_id int NOT NULL,
    order_id    int,
    priority    text NOT NULL,
    status      text NOT NULL,
    subject     text NOT NULL,
    opened_at   timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE tickets REPLICA IDENTITY FULL;
INSERT INTO tickets (ticket_id, customer_id, order_id, priority, status, subject, opened_at)
SELECT i,
       1 + (i * 7919) % 199,
       i,
       CASE WHEN i % 200 = 0 THEN 'high' ELSE 'normal' END,
       CASE WHEN i % 200 = 0 THEN 'open' ELSE 'closed' END,
       'Where is order ' || i || '?',
       now() - (i % 90) * interval '1 day'
FROM generate_series(4, 2000, 4) AS i;
CREATE PUBLICATION mz_source FOR ALL TABLES;
