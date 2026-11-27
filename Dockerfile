# CareerAdapt AI web server for a public deployment (5.87). See docs/TRIEN_KHAI.md.
#
#     docker compose up -d --build        # app + HTTPS proxy + daily backups
#
# The image holds the code and the reviewed seed data (data/*.json, data/knowledge). Accounts, learner records,
# logs and backups live in the /var/lib/careeradapt volume, never in the image. .env and the local databases are
# kept out of the build by .dockerignore, so no secret or user data is baked in.
# (sandbox/Dockerfile is a different image: the one that runs learners' code when CAREERADAPT_SANDBOX=docker.)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp \
    CAREERADAPT_ENV=production \
    CAREERADAPT_OPEN_BROWSER=false \
    HOST=0.0.0.0 \
    PORT=8000 \
    CAREERADAPT_DB=/var/lib/careeradapt/careeradapt.sqlite3 \
    CAREERADAPT_ACCOUNTS_DB=/var/lib/careeradapt/accounts.sqlite3 \
    CAREERADAPT_STATE_PATH=/var/lib/careeradapt/learner_state_v1.json \
    CAREERADAPT_QUESTION_BANK_OVERRIDES_PATH=/var/lib/careeradapt/question_bank_overrides_v1.json \
    CAREERADAPT_LOG_DIR=/var/lib/careeradapt/logs \
    CAREERADAPT_BACKUP_DIR=/var/lib/careeradapt/backups

WORKDIR /app
# Exact versions the test suite passed with.
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock

COPY backend ./backend
COPY frontend ./frontend
COPY data ./data
COPY scripts ./scripts
COPY run.py ./

# An unprivileged user owns only the data volume; the code stays read-only to it.
RUN useradd --system --uid 10001 --home-dir /var/lib/careeradapt careeradapt \
    && mkdir -p /var/lib/careeradapt \
    && chown careeradapt:careeradapt /var/lib/careeradapt
USER careeradapt
VOLUME ["/var/lib/careeradapt"]
EXPOSE 8000

# Ready = both databases answer (GET /health/ready); the proxy only sends traffic to a ready server.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4).status == 200 else 1)"

CMD ["python", "run.py"]
