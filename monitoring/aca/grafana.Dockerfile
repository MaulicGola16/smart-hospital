# Grafana for ACA: provisioning + 6 dashboards baked in; datasource URLs use ACA internal DNS (port 80)
FROM grafana/grafana:11.2.0
COPY grafana/provisioning /etc/grafana/provisioning
COPY grafana/dashboards /var/lib/grafana/dashboards
USER root
RUN sed -i 's#http://prometheus:9090#http://prometheus#; s#http://loki:3100#http://loki#; s#http://alertmanager:9093#http://alertmanager#; s#http://jaeger:16686#http://jaeger#' /etc/grafana/provisioning/datasources/datasources.yml
USER grafana
