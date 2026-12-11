FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY package*.json ./
RUN npm ci
COPY index.html vite.config.js ./
COPY src ./src
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FRONTEND_DIST=/app/frontend
WORKDIR /app/backend
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home volunteer
COPY backend ./
COPY --from=frontend /frontend/dist /app/frontend
USER volunteer
EXPOSE 10000
CMD ["bash", "scripts/render-start.sh"]
