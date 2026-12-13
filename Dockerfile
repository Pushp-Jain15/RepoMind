FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/src ./src
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 REPOMIND_DATABASE_URL=sqlite:////data/repomind.db
RUN mkdir /data && chown 10001:10001 /data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY training_data ./training_data
COPY --from=frontend /build/dist ./frontend/dist
USER 10001:10001
EXPOSE 8765
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8765"]
