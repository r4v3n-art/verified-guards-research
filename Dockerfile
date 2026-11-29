# Offline archive replay only. Mount the checkout read-only at /repo.
FROM docker.io/library/python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY research/circuit_repair/requirements-replay-linux.txt /tmp/replay-requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /tmp/replay-requirements.txt \
    && rm /tmp/replay-requirements.txt
WORKDIR /repo
USER 65534:65534
ENTRYPOINT ["/bin/bash", "scripts/replay.sh"]
CMD ["--circuit"]
