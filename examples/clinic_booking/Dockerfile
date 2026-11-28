FROM python:3.12-slim
WORKDIR /app
COPY clinic.py notify.py server.py backup.py ./
COPY static ./static
ENV HOST=0.0.0.0 PORT=8000 CLINIC_DB=/data/clinic.db PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8000
RUN useradd --create-home clinic && mkdir -p /data && chown clinic /data
USER clinic
CMD ["python", "server.py"]
