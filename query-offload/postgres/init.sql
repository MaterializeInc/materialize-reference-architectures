-- Copyright Materialize, Inc. and contributors. All rights reserved.
--
-- Use of this software is governed by the Business Source License
-- included in the LICENSE file at the root of this repository.
--
-- As of the Change Date specified in that file, in accordance with
-- the Business Source License, use of this software will be governed
-- by the Apache License, Version 2.0.

-- The primary database of a project-tracking app. The app writes here, and
-- until you offload it, the app's workspace page reads here too.

CREATE EXTENSION pg_stat_statements;

CREATE TABLE workspaces (
    workspace_id integer PRIMARY KEY,
    name         text NOT NULL
);

CREATE TABLE projects (
    project_id   integer PRIMARY KEY,
    workspace_id integer NOT NULL REFERENCES workspaces,
    name         text NOT NULL
);

CREATE TABLE tasks (
    task_id    serial PRIMARY KEY,
    project_id integer NOT NULL REFERENCES projects,
    title      text NOT NULL,
    status     text NOT NULL CHECK (status IN ('todo', 'in_progress', 'done'))
);

CREATE TABLE comments (
    comment_id serial PRIMARY KEY,
    task_id    integer NOT NULL REFERENCES tasks,
    body       text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX ON projects (workspace_id);
CREATE INDEX ON tasks (project_id);
CREATE INDEX ON comments (task_id);

-- The query behind the workspace page: every project in a workspace with its
-- task and comment counts. Materialize runs the same definition, so the app
-- issues identical SQL against either database.
CREATE VIEW workspace_overview AS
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

-- 50 workspaces, 10 projects each, 200 tasks per project, 15 comments per task.
INSERT INTO workspaces
SELECT w, 'Workspace ' || w FROM generate_series(1, 50) w;

INSERT INTO projects
SELECT p, (p - 1) / 10 + 1, 'Project ' || p FROM generate_series(1, 500) p;

INSERT INTO tasks (project_id, title, status)
SELECT (n - 1) / 200 + 1, 'Task ' || n,
       (ARRAY['todo', 'in_progress', 'done'])[n % 3 + 1]
FROM generate_series(1, 100000) n;

INSERT INTO comments (task_id, body, created_at)
SELECT (n - 1) / 15 + 1, 'Comment ' || n, now() - (n % 10000) * interval '1 minute'
FROM generate_series(1, 1500000) n;

ANALYZE;

-- Materialize reads these tables through logical replication.
ALTER TABLE workspaces REPLICA IDENTITY FULL;
ALTER TABLE projects   REPLICA IDENTITY FULL;
ALTER TABLE tasks      REPLICA IDENTITY FULL;
ALTER TABLE comments   REPLICA IDENTITY FULL;

CREATE PUBLICATION mz_source FOR TABLE workspaces, projects, tasks, comments;
