FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY spectra ./spectra
COPY scripts ./scripts
ENV SPECTRA_DATA_DIR=/data
VOLUME /data
EXPOSE 8765
CMD ["uvicorn", "spectra.api.main:app", "--host", "0.0.0.0", "--port", "8765", "--workers", "1"]
