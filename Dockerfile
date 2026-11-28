FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN pip install --no-cache-dir setuptools -r requirements.txt

COPY pyproject.toml .
COPY src/ src/
RUN pip install --no-deps --no-build-isolation .

COPY scripts/ scripts/

CMD ["python", "scripts/discover_stations.py"]
