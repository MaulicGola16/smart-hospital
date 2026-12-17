FROM grafana/loki:3.1.1
COPY loki/loki-config.yml /etc/loki/local-config.yaml
