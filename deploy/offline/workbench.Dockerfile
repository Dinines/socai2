FROM python:3.11-slim
WORKDIR /build
COPY . .
RUN python -m pip install --no-cache-dir .
WORKDIR /app
USER 10001:10001
ENTRYPOINT ["python", "-m", "investigation_test"]
CMD ["--help"]
