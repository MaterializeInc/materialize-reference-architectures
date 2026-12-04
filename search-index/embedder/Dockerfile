# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir fastembed==0.7.3
ENV FASTEMBED_CACHE_PATH=/models
# Download the model at build time so the stack starts without network access.
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')" \
    && ln -s "$(dirname "$(find /models -name model_optimized.onnx)")" /model
# Never check HuggingFace for model updates at run time.
ENV HF_HUB_OFFLINE=1
COPY server.py .
ENV PYTHONUNBUFFERED=1
CMD ["python", "server.py"]
