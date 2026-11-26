# Build from the repository root:  docker build -f packaging/Dockerfile -t kneedeck .
FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY kneedeck ./kneedeck
RUN pip install --no-cache-dir . && rm -rf build

ENV KNEEDECK_DATA=/data
VOLUME ["/data"]
EXPOSE 7520
USER 1000:1000
CMD ["kneedeck", "server"]
