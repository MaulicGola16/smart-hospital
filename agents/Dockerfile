# agents service: 7 agents with A2A endpoints + MCP server. Build context: repository root.
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY common/requirements.txt /tmp/requirements.txt
COPY agents/requirements.txt /tmp/agents-requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt -r /tmp/agents-requirements.txt
COPY common /app/common
COPY agents/app /app/app
COPY data/kb /app/kb
RUN useradd -u 10001 -m appuser
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["python", "-m", "app.main"]
