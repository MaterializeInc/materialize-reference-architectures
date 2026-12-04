# Copyright Materialize, Inc. and contributors. All rights reserved.
#
# Use of this software is governed by the Business Source License
# included in the LICENSE file at the root of this repository.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0.

# Kafka Connect with the two plugins this pipeline needs. The OpenSearch
# connector 4.x requires Java 21, which cp-kafka-connect 8.x ships.
FROM confluentinc/cp-kafka-connect:8.0.0

ARG OPENSEARCH_CONNECTOR_VERSION=4.0.0
ARG PERFECT_EMBEDDING_VERSION=0.2.0

USER root
RUN mkdir -p /usr/share/local-connect-plugins \
    && cd /usr/share/local-connect-plugins \
    && curl -fsSL -o os.zip https://github.com/Aiven-Open/opensearch-connector-for-apache-kafka/releases/download/v${OPENSEARCH_CONNECTOR_VERSION}/opensearch-connector-for-apache-kafka-${OPENSEARCH_CONNECTOR_VERSION}.zip \
    && curl -fsSL -o pe.zip https://github.com/MaterializeInc/perfect-embedding/releases/download/v${PERFECT_EMBEDDING_VERSION}/perfect-embeddings-smt-${PERFECT_EMBEDDING_VERSION}.zip \
    && jar xf os.zip && jar xf pe.zip && rm os.zip pe.zip \
    && chown -R appuser /usr/share/local-connect-plugins

# NOTE: The worker classpath registers Jackson modules (blackbird, jdk8) as
# services. The OpenSearch connector bundles its own Jackson and calls
# findAndRegisterModules(), which discovers the worker's modules and fails the
# task with "... not a subtype". Removing the service registrations keeps the
# classes, which the worker still uses directly.
RUN python3 - <<'PY'
import glob, shutil, zipfile
SERVICE = "META-INF/services/com.fasterxml.jackson.databind.Module"
for path in glob.glob("/usr/share/java/**/jackson-*.jar", recursive=True):
    with zipfile.ZipFile(path) as src:
        if SERVICE not in src.namelist():
            continue
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            if item.filename != SERVICE:
                dst.writestr(item, src.read(item.filename))
    shutil.move(tmp, path)
PY
USER appuser
