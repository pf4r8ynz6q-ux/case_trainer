# Case Trainer website. Build: docker build -t case-trainer .   Run: see README_WEB.md
FROM python:3.12-slim
WORKDIR /app
COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt
COPY . .
ENV CT_PROXY=1 CT_DB=/data/case_trainer.db PYTHONUNBUFFERED=1
RUN mkdir -p /data && useradd --system --home /app app && chown -R app /data /app
USER app
EXPOSE 8080
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "2", "--access-logfile", "-", "wsgi:app"]
