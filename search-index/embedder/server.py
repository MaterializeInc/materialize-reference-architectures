# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

"""A local embedding service that speaks the OpenAI embeddings API.

perfect-embedding calls it from Kafka Connect, and the UI calls it to embed
search queries. Point both at https://api.openai.com/v1/embeddings to use a
hosted model instead. GET /stats reports how many texts it has embedded, per
caller.
"""

import json
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from fastembed import TextEmbedding

# The Dockerfile downloads the model to /model at build time.
MODEL = TextEmbedding("BAAI/bge-small-en-v1.5", specific_model_path="/model")
LOCK = threading.Lock()
CALLS: Counter[str] = Counter()


class Handler(BaseHTTPRequestHandler):
    def send(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/stats":
            with LOCK:
                self.send(200, dict(CALLS))
        else:
            self.send(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/v1/embeddings":
            self.send(404, {"error": "not found"})
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        texts = request["input"]
        if isinstance(texts, str):
            texts = [texts]
        # The UI tags its requests so /stats can separate query embeddings
        # from the document embeddings the pipeline pays for.
        caller = self.headers.get("X-Caller", "pipeline")
        with LOCK:
            vectors = list(MODEL.embed(texts))
            CALLS[caller] += len(texts)
        self.send(
            200,
            {
                "object": "list",
                "model": request.get("model", "bge-small-en-v1.5"),
                "data": [
                    {"object": "embedding", "index": i, "embedding": v.tolist()}
                    for i, v in enumerate(vectors)
                ],
            },
        )

    def log_message(self, format: str, *args: Any) -> None:
        pass


if __name__ == "__main__":
    print("Embedder on :8000", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
