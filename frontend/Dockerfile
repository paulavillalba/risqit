# Stage 1: build the SPA with Node.
FROM node:22.23.0-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Stage 2: serve it with nginx as a non-root user (listens on 8080/8443 inside the container).
FROM nginxinc/nginx-unprivileged:1.28.0-alpine AS runtime
COPY --from=build /app/dist /usr/share/nginx/html
# Reverse-proxy config comes from the "nginx" additional build context (infra/nginx).
COPY --from=nginx default.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080 8443
