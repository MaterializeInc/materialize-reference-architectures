# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

"""Connection settings shared by the setup script and the app."""

import os
import time

import psycopg

# The Postgres server without a database: each service has its own.
PG_URL = os.environ.get("PG_URL", "postgresql://postgres:postgres@localhost:5432")
MZ_URL = os.environ.get("MZ_URL", "postgresql://materialize@localhost:6875/materialize")
MCP_URL = os.environ.get("MCP_URL", "http://localhost:6876/api/mcp/agent")


def connect(url: str, retries: int = 60, **kwargs) -> psycopg.Connection:
    """Connects with autocommit, retrying while the service starts."""
    for attempt in range(retries):
        try:
            return psycopg.connect(url, autocommit=True, **kwargs)
        except psycopg.OperationalError:
            if attempt == retries - 1:
                raise
            time.sleep(1)
    raise AssertionError("unreachable")


def service(name: str) -> psycopg.Connection:
    """Connects to one microservice's database."""
    return connect(f"{PG_URL}/{name}")
