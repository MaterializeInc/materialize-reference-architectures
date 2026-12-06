# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

"""Runs materialize/setup.sql against Materialize. Safe to run repeatedly."""

import os
from pathlib import Path

import psycopg

from common import MZ_URL, connect

SETUP_SQL = Path(
    os.environ.get(
        "SETUP_SQL", Path(__file__).parent.parent / "materialize" / "setup.sql"
    )
)


def main() -> None:
    sql = SETUP_SQL.read_text()
    with connect(MZ_URL) as conn:
        # Materialize runs one DDL statement per query, so split the script.
        lines = [
            line for line in sql.splitlines() if not line.lstrip().startswith("--")
        ]
        for statement in "\n".join(lines).split(";"):
            if not statement.strip():
                continue
            try:
                conn.execute(statement.encode())
            except psycopg.Error as e:
                # CREATE ROLE has no IF NOT EXISTS, so a rerun hits this.
                if "already exists" not in str(e):
                    raise
    print("Materialize setup complete.")


if __name__ == "__main__":
    main()
