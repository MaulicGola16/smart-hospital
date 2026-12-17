#!/usr/bin/env bash
# Roll out a new image tag to every service as a new Container Apps revision (Cloud Shell). Usage: TAG=v2 bash infra/azure/update.sh
RG=${RG:-Azure}; SUF=${SUF:-mg7q}; TAG=${TAG:-v2}; ACR=acrsmarthosp$SUF.azurecr.io
ID_ID=$(az identity show -g $RG -n id-smarthosp-$SUF --query id -o tsv)
for s in identity patient doctor-staff appointment emr lab pharmacy billing bed-ward notification gateway agents orchestrator; do
  echo "== $s -> $TAG"; az containerapp update -g $RG -n $s --image $ACR/$s:$TAG --set-env-vars GIT_SHA=$TAG -o none
done
echo "== grafana: admin password from Key Vault"
az containerapp secret set -g $RG -n grafana --secrets "gfadmin=keyvaultref:https://kv-smarthosp-$SUF.vault.azure.net/secrets/grafana-admin-password,identityref:$ID_ID" -o none
az containerapp update -g $RG -n grafana --set-env-vars GF_SECURITY_ADMIN_PASSWORD=secretref:gfadmin GF_AUTH_ANONYMOUS_ENABLED=true GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer -o none
az containerapp list -g $RG --query "[?contains(properties.environmentId,'cae-smarthosp-$SUF')].{name:name,status:properties.runningStatus,revision:properties.latestRevisionName}" -o table
