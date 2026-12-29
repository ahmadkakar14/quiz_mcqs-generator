FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -m web && mkdir /data && chown web /data
USER web
ENV PRODUCTION=1 DB_PATH=/data/quiz.db
EXPOSE 8000
CMD ["python", "serve.py"]
