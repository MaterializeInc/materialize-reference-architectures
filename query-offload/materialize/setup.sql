-- Copyright Materialize, Inc. and contributors. All rights reserved.
--
-- Use of this software is governed by the Business Source License
-- included in the LICENSE file at the root of this repository.
--
-- As of the Change Date specified in that file, in accordance with
-- the Business Source License, use of this software will be governed
-- by the Apache License, Version 2.0.

-- Separate clusters, so page-load reads never compete with ingestion.
CREATE CLUSTER IF NOT EXISTS ingest (SIZE = '100cc');
CREATE CLUSTER IF NOT EXISTS serving (SIZE = '100cc');

-- Ingest the primary database with change data capture.
CREATE SECRET IF NOT EXISTS pg_password AS 'postgres';

CREATE CONNECTION IF NOT EXISTS pg_conn TO POSTGRES (
    HOST 'postgres',
    PORT 5432,
    USER 'postgres',
    PASSWORD SECRET pg_password,
    DATABASE 'tracker'
);

CREATE SOURCE IF NOT EXISTS app_db
    IN CLUSTER ingest
    FROM POSTGRES CONNECTION pg_conn (PUBLICATION 'mz_source');

CREATE TABLE IF NOT EXISTS workspaces FROM SOURCE app_db (REFERENCE public.workspaces);
CREATE TABLE IF NOT EXISTS projects   FROM SOURCE app_db (REFERENCE public.projects);
CREATE TABLE IF NOT EXISTS tasks      FROM SOURCE app_db (REFERENCE public.tasks);
CREATE TABLE IF NOT EXISTS comments   FROM SOURCE app_db (REFERENCE public.comments);

-- The same definition as the view in postgres/init.sql.
CREATE VIEW IF NOT EXISTS workspace_overview AS
SELECT p.workspace_id, p.project_id, p.name AS project_name,
       t.open_tasks, t.done_tasks, c.comments, c.last_comment_at
FROM projects p
CROSS JOIN LATERAL (
    SELECT count(*) FILTER (WHERE status <> 'done') AS open_tasks,
           count(*) FILTER (WHERE status = 'done') AS done_tasks
    FROM tasks
    WHERE tasks.project_id = p.project_id
) t
CROSS JOIN LATERAL (
    SELECT count(*) AS comments, max(comments.created_at) AS last_comment_at
    FROM comments
    JOIN tasks USING (task_id)
    WHERE tasks.project_id = p.project_id
) c;

-- Keep the results in memory, keyed by the column the page filters on.
CREATE INDEX IF NOT EXISTS workspace_overview_idx
    IN CLUSTER serving
    ON workspace_overview (workspace_id);
