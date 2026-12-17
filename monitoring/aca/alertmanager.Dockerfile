FROM prom/alertmanager:v0.27.0
COPY alertmanager/alertmanager.aca.yml /etc/alertmanager/alertmanager.yml
