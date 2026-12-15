# The operator pins the role's current image and UID/GID before an offline build.
# Supply a separate context for each target with only its verified wheel directory.
ARG BASE_IMAGE
FROM ${BASE_IMAGE} AS runtime
ARG RUNTIME_USER
USER 0:0
WORKDIR /app
RUN test -n "${RUNTIME_USER}" && rm -rf /app/app /app/agents /app/investigation_http
ENV PYTHONPATH=/opt/investigation-deps:/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY manifest.json /opt/investigation-source.json
HEALTHCHECK NONE
ENTRYPOINT []
CMD ["python", "-c", "raise SystemExit('explicit role command required')"]

FROM runtime AS api
COPY services/api/app /app/app
COPY services/api/investigation_http /app/investigation_http
USER ${RUNTIME_USER}

FROM runtime AS fusion
COPY services/fusion/app /app/app
USER ${RUNTIME_USER}

FROM runtime AS memory-deps
COPY services/api/requirements-investigation-task-memory.txt /tmp/requirements.txt
COPY wheels/memory /tmp/wheels
RUN python -B -m pip install --no-index --no-cache-dir --find-links=/tmp/wheels --target=/opt/investigation-deps -r /tmp/requirements.txt

FROM runtime AS dispatcher
COPY --from=memory-deps /opt/investigation-deps /opt/investigation-deps
COPY services/api/app /app/app
COPY services/agents/app /app/agents/app
COPY deploy/local-investigation/product/dispatcher/probe.py /opt/probe.py
USER ${RUNTIME_USER}

FROM runtime AS tokenizer-deps
COPY deploy/aisoc21/requirements-investigation-tokenizer.txt /tmp/requirements.txt
COPY wheels/tokenizer /tmp/wheels
RUN python -B -m pip install --no-index --no-cache-dir --find-links=/tmp/wheels --target=/opt/investigation-deps -r /tmp/requirements.txt

FROM runtime AS tokenizer
COPY --from=tokenizer-deps /opt/investigation-deps /opt/investigation-deps
COPY deploy/aisoc21/investigation_tokenizer.py /app/investigation_tokenizer.py
USER ${RUNTIME_USER}
