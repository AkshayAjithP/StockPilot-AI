# Stage 1: Build React SPA with same-origin API base URL
FROM node:22-alpine AS frontend-builder

WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./

ENV VITE_API_BASE_URL=""
RUN npm run build

# Stage 2: Unprivileged nginx gateway serving SPA + proxying /api/** to stockpilot-api
FROM nginxinc/nginx-unprivileged:1.27-alpine AS runtime

COPY --from=frontend-builder /app/frontend/dist /usr/share/nginx/html
COPY gateway/nginx.conf.template /etc/nginx/templates/default.conf.template

ENV PORT=8080 \
    API_UPSTREAM_URL=https://stockpilot-api-obt7hlkdka-as.a.run.app \
    API_UPSTREAM_HOST=stockpilot-api-obt7hlkdka-as.a.run.app \
    NGINX_ENVSUBST_FILTER="^(PORT|API_UPSTREAM_URL|API_UPSTREAM_HOST)$"

EXPOSE 8080

CMD ["nginx", "-g", "daemon off;"]
