FROM python:3.12-slim
WORKDIR /app
COPY requirements-claude.txt ./
RUN pip install --no-cache-dir -r requirements-claude.txt
COPY taxaudit.py llm.py server.py ./
COPY static ./static
ENV HOST=0.0.0.0 PORT=8010 TAXAUDIT_DB=/data/taxaudit.db PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8010
RUN useradd --create-home audit && mkdir -p /data && chown audit /data
USER audit
CMD ["python", "server.py"]
