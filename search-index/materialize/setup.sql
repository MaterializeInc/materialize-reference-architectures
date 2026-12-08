-- Copyright Materialize, Inc. and contributors. All rights reserved.
--
-- Use of this software is governed by the Business Source License
-- included in the LICENSE file at the root of this repository.
--
-- As of the Change Date specified in that file, in accordance with
-- the Business Source License, use of this software will be governed
-- by the Apache License, Version 2.0.

-- 1. Ingest the operational database with change data capture.

CREATE SECRET IF NOT EXISTS pg_password AS 'postgres';

CREATE CONNECTION IF NOT EXISTS pg_conn TO POSTGRES (
    HOST 'postgres',
    PORT 5432,
    USER 'postgres',
    PASSWORD SECRET pg_password,
    DATABASE 'store'
);

CREATE SOURCE IF NOT EXISTS store
    FROM POSTGRES CONNECTION pg_conn (PUBLICATION 'mz_source');

CREATE TABLE IF NOT EXISTS brands FROM SOURCE store (REFERENCE public.brands);
CREATE TABLE IF NOT EXISTS categories FROM SOURCE store (REFERENCE public.categories);
CREATE TABLE IF NOT EXISTS products FROM SOURCE store (REFERENCE public.products);
CREATE TABLE IF NOT EXISTS prices FROM SOURCE store (REFERENCE public.prices);
CREATE TABLE IF NOT EXISTS inventory FROM SOURCE store (REFERENCE public.inventory);
CREATE TABLE IF NOT EXISTS reviews FROM SOURCE store (REFERENCE public.reviews);

-- 2. Define the search document: one row per product, joined across tables.
--    `content` is the text to embed. The other columns are filter and ranking
--    attributes that change often and never need a new embedding.

CREATE MATERIALIZED VIEW IF NOT EXISTS product_search AS
WITH stock AS (
    SELECT product_id, sum(units)::int AS units
    FROM inventory
    GROUP BY product_id
),
ratings AS (
    SELECT product_id,
           round(avg(rating), 2)::float8 AS rating,
           count(*)::int AS review_count
    FROM reviews
    GROUP BY product_id
)
SELECT p.product_id,
       p.name,
       b.name AS brand,
       c.name AS category,
       p.name || '. ' || b.name || ' ' || c.name || '. ' || p.description AS content,
       pr.price::float8 AS price,
       coalesce(s.units, 0) AS units,
       coalesce(s.units, 0) > 0 AS in_stock,
       coalesce(r.rating, 0) AS rating,
       coalesce(r.review_count, 0) AS review_count
FROM products p
JOIN brands b USING (brand_id)
JOIN categories c USING (category_id)
JOIN prices pr USING (product_id)
LEFT JOIN stock s USING (product_id)
LEFT JOIN ratings r USING (product_id);

-- 3. Sink every change to the search document to Kafka.

CREATE CONNECTION IF NOT EXISTS kafka_conn TO KAFKA (
    BROKER 'redpanda:9092',
    SECURITY PROTOCOL PLAINTEXT
);

CREATE CONNECTION IF NOT EXISTS csr_conn TO CONFLUENT SCHEMA REGISTRY (
    URL 'http://redpanda:8081'
);

CREATE SINK IF NOT EXISTS product_search_sink
    FROM product_search
    INTO KAFKA CONNECTION kafka_conn (TOPIC 'product_search_v1')
    KEY (product_id) NOT ENFORCED
    FORMAT AVRO USING CONFLUENT SCHEMA REGISTRY CONNECTION csr_conn
    ENVELOPE DEBEZIUM;
