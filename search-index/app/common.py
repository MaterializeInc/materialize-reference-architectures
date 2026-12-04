# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

"""Connection settings shared by the setup script, simulator, and UI."""

import json
import os
import time
import urllib.request
from typing import Any

import psycopg

PG_URL = os.environ.get("PG_URL", "postgresql://postgres:postgres@localhost:5432/store")
MZ_URL = os.environ.get("MZ_URL", "postgresql://materialize@localhost:6875/materialize")
OPENSEARCH_URL = os.environ.get("OPENSEARCH_URL", "http://localhost:9200")
CONNECT_URL = os.environ.get("CONNECT_URL", "http://localhost:8083")
EMBEDDER_URL = os.environ.get("EMBEDDER_URL", "http://localhost:8000")
INDEX = "product_search_v1"
ALIAS = "products"

# With OPENAI_API_KEY set, the pipeline and the UI embed with OpenAI.
# Otherwise both use the local embedder. Either way vectors have 384
# dimensions, which opensearch/index.json declares.
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
if OPENAI_API_KEY:
    EMBEDDINGS_URL = "https://api.openai.com/v1/embeddings"
    EMBEDDINGS_MODEL = "text-embedding-3-small"
else:
    EMBEDDINGS_URL = f"{EMBEDDER_URL}/v1/embeddings"
    EMBEDDINGS_MODEL = "bge-small-en-v1.5"
DIMENSIONS = 384


def connect(url: str, retries: int = 60) -> psycopg.Connection:
    """Connects with autocommit, retrying while the service starts."""
    for attempt in range(retries):
        try:
            return psycopg.connect(url, autocommit=True)
        except psycopg.OperationalError:
            if attempt == retries - 1:
                raise
            time.sleep(1)
    raise AssertionError("unreachable")


def http(
    method: str,
    url: str,
    body: Any = None,
    headers: dict[str, str] | None = None,
) -> Any:
    """Sends a JSON request and returns the decoded JSON response."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read()
    return json.loads(raw) if raw else None


def embed(text: str) -> list[float]:
    """Embeds a search query with the same model the pipeline uses."""
    headers = {"X-Caller": "query"}
    body: dict[str, Any] = {"model": EMBEDDINGS_MODEL, "input": text}
    if OPENAI_API_KEY:
        headers["Authorization"] = f"Bearer {OPENAI_API_KEY}"
        body["dimensions"] = DIMENSIONS
    return http("POST", EMBEDDINGS_URL, body, headers)["data"][0]["embedding"]
