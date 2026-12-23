# FIRELINE 360 web image: builds the frontend and serves it with an unprivileged nginx that also proxies /api to the
# backend container on the same origin. Build context: repository root (see docker-compose.yml).
FROM node:22-alpine AS build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY --from=build /src/dist /usr/share/nginx/html
COPY deploy/nginx/fireline-security-headers.conf /etc/nginx/snippets/fireline-security-headers.conf
COPY deploy/docker/nginx-http.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
