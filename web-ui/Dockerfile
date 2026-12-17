FROM nginxinc/nginx-unprivileged:1.27-alpine

ENV GATEWAY_URL=http://gateway:8000

COPY --chown=nginx:nginx index.html app.js styles.css /usr/share/nginx/html/
COPY --chown=nginx:nginx nginx.conf /etc/nginx/templates/default.conf.template

USER nginx
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
