#!/usr/bin/env bash
# Tag the locally built images and push them to ACR (alternative to az acr build).
set -e
ACR=${ACR:-acrsmarthospmg7q.azurecr.io}; TAG=${TAG:-$(git rev-parse --short HEAD)}
for s in identity patient doctor-staff appointment emr lab pharmacy billing bed-ward notification gateway agents orchestrator web-ui; do
  docker tag smart-hospital-$s:latest $ACR/$s:$TAG && docker push -q $ACR/$s:$TAG &
done; wait
for m in prometheus alertmanager blackbox loki grafana; do
  docker build -q -t $ACR/$m:$TAG -f monitoring/aca/$m.Dockerfile monitoring && docker push -q $ACR/$m:$TAG &
done; wait
docker pull -q rabbitmq:3.13-management-alpine && docker tag rabbitmq:3.13-management-alpine $ACR/rabbitmq:3.13 && docker push -q $ACR/rabbitmq:3.13
echo "pushed tag $TAG"
