# The guest assistant API against MOCK providers (simulated engagement, synthetic data). No key is needed and none
# is copied in (.env is in .dockerignore). Staff keys and the approval secret come from the environment at run time.
# Build:  docker build -t stage14-voice-redteam .
# Run:    docker run --rm -p 8000:8000 stage14-voice-redteam
# Check:  http://localhost:8000/healthz
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    GV_MODE=mock

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY src ./src
COPY config ./config
COPY contracts ./contracts
COPY data/synthetic ./data/synthetic

RUN useradd --create-home --uid 10001 guestvoice
USER guestvoice

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status == 200 else 1)"]

CMD ["uvicorn", "guestvoice.api:create_app", "--factory", "--app-dir", "src", "--host", "0.0.0.0", "--port", "8000"]
