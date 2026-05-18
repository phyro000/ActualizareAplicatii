FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py .
COPY publish.py .

RUN mkdir -p /app/apps
EXPOSE 5000

CMD ["python", "-u", "server.py"]
