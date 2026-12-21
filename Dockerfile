# Case Trainer website. Build: docker build -t case-trainer .   Run: see docs/WEB.md
FROM python:3.12-slim
WORKDIR /app
COPY web/requirements.txt web/requirements.txt
RUN pip install --no-cache-dir -r web/requirements.txt
COPY . .
# compiled once here, so a container waking up does not compile every module first
RUN python -m compileall -q casetrainer web plugins
ENV CT_PROXY=1 CT_DB=/data/case_trainer.db PYTHONUNBUFFERED=1
RUN mkdir -p /data && useradd --system --home /app app && chown -R app /data /app
USER app
EXPOSE 8080
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "4", "--access-logfile", "-", "web.wsgi:app"]
