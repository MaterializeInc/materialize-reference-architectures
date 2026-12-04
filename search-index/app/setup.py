# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

"""Sets up Materialize, the OpenSearch index, and the Kafka Connect connector.

Safe to run repeatedly.
"""

import json
import time
import urllib.error
from pathlib import Path

from common import (
    ALIAS,
    CONNECT_URL,
    EMBEDDINGS_MODEL,
    EMBEDDINGS_URL,
    INDEX,
    MZ_URL,
    OPENAI_API_KEY,
    OPENSEARCH_URL,
    DIMENSIONS,
    connect,
    http,
)

ROOT = Path("/config")


def wait_for(url: str) -> None:
    for _ in range(120):
        try:
            http("GET", url)
            return
        except (urllib.error.URLError, ConnectionError):
            time.sleep(1)
    raise TimeoutError(url)


def setup_materialize() -> None:
    sql = (ROOT / "materialize" / "setup.sql").read_text()
    lines = [line for line in sql.splitlines() if not line.lstrip().startswith("--")]
    with connect(MZ_URL) as conn:
        # Materialize runs one DDL statement per query, so split the script.
        for statement in "\n".join(lines).split(";"):
            if statement.strip():
                conn.execute(statement.encode())
    print("Materialize: source, product_search view, and sink are ready.")


def setup_opensearch() -> None:
    wait_for(OPENSEARCH_URL)
    pipeline = json.loads((ROOT / "opensearch" / "hybrid-pipeline.json").read_text())
    http("PUT", f"{OPENSEARCH_URL}/_search/pipeline/hybrid", pipeline)
    try:
        http("GET", f"{OPENSEARCH_URL}/{INDEX}")
        print(f"OpenSearch: index {INDEX} already exists.")
        return
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    # The connector does not create the knn mapping, so the index must exist
    # before the connector writes to it.
    index = json.loads((ROOT / "opensearch" / "index.json").read_text())
    http("PUT", f"{OPENSEARCH_URL}/{INDEX}", index)
    http(
        "POST",
        f"{OPENSEARCH_URL}/_aliases",
        {"actions": [{"add": {"index": INDEX, "alias": ALIAS}}]},
    )
    print(f"OpenSearch: created index {INDEX}, alias {ALIAS}, and hybrid pipeline.")


def setup_connector() -> None:
    wait_for(f"{CONNECT_URL}/connectors")
    connector = json.loads((ROOT / "connect" / "connector.json").read_text())
    config = connector["config"]
    config["transforms.embed.openai.endpoint"] = EMBEDDINGS_URL
    config["transforms.embed.openai.model"] = EMBEDDINGS_MODEL
    # The local embedder ignores the key, but perfect-embedding requires one.
    config["transforms.embed.openai.api.key"] = OPENAI_API_KEY or "local"
    if OPENAI_API_KEY:
        config["transforms.embed.openai.dimensions"] = str(DIMENSIONS)
    http("PUT", f"{CONNECT_URL}/connectors/{connector['name']}/config", config)
    print(f"Kafka Connect: connector {connector['name']} embeds with {EMBEDDINGS_URL}.")


if __name__ == "__main__":
    setup_materialize()
    setup_opensearch()
    setup_connector()
