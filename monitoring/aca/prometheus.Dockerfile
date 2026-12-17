# Prometheus for Azure Container Apps: config + rules baked in (build context: monitoring/)
FROM prom/prometheus:v2.54.1
COPY prometheus/prometheus.aca.yml /etc/prometheus/prometheus.yml
COPY prometheus/rules /etc/prometheus/rules
