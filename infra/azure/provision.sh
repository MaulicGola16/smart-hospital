#!/usr/bin/env bash
# Smart Hospital - Azure foundation (Phase 2). Idempotent-ish: re-running skips existing resources.
# Usage: RG=Azure LOC=westus SUF=mg7q PG_PASSWORD=... bash infra/azure/provision.sh
set -uo pipefail
RG=${RG:-Azure}; LOC=${LOC:-westus}; SUF=${SUF:-mg7q}
SB=sb-smarthosp-$SUF; PG=pg-smarthosp-$SUF; ACR=acrsmarthosp$SUF; CAE=cae-smarthosp-$SUF
KV=kv-smarthosp-$SUF; SRCH=srch-smarthosp-$SUF; ST=stsmarthosp$SUF; ID=id-smarthosp-$SUF
TOPIC=hospital-events
: "${PG_PASSWORD:?set PG_PASSWORD (never commit it)}"

echo "== ACR"; az acr create -g $RG -n $ACR --sku Basic -l $LOC -o none
echo "== identity"; az identity create -g $RG -n $ID -l $LOC -o none
ID_ID=$(az identity show -g $RG -n $ID --query id -o tsv); ID_PRINCIPAL=$(az identity show -g $RG -n $ID --query principalId -o tsv)
# Event broker: Microsoft.ServiceBus is not registered on this training subscription, so RabbitMQ runs as a
# container app (topic exchange + per-consumer quorum queues with dead-letter queues). Code also supports
# Azure Service Bus (BROKER=servicebus) - see infra/azure/servicebus.sh.
echo "== Storage"; az storage account create -g $RG -n $ST -l $LOC --sku Standard_LRS --min-tls-version TLS1_2 --allow-blob-public-access false -o none
echo "== AI Search"; az search service create -g $RG -n $SRCH -l $LOC --sku free -o none 2>/dev/null || az search service create -g $RG -n $SRCH -l $LOC --sku basic -o none

echo "== Key Vault"; az keyvault create -g $RG -n $KV -l $LOC --enable-rbac-authorization true -o none
KV_ID=$(az keyvault show -g $RG -n $KV --query id -o tsv)
ME=$(az ad signed-in-user show --query id -o tsv)
az role assignment create --assignee-object-id $ME --assignee-principal-type User --role "Key Vault Secrets Officer" --scope $KV_ID -o none
az role assignment create --assignee-object-id $ID_PRINCIPAL --assignee-principal-type ServicePrincipal --role "Key Vault Secrets User" --scope $KV_ID -o none
az role assignment create --assignee-object-id $ID_PRINCIPAL --assignee-principal-type ServicePrincipal --role AcrPull --scope $(az acr show -n $ACR --query id -o tsv) -o none

echo "== VNet (TCP ingress for RabbitMQ needs a VNet-integrated environment)"
az network vnet create -g $RG -n vnet-smarthosp-$SUF -l $LOC --address-prefixes 10.60.0.0/16 -o none
az network vnet subnet create -g $RG --vnet-name vnet-smarthosp-$SUF -n snet-cae --address-prefixes 10.60.0.0/23 \
   --delegations Microsoft.App/environments -o none
SUBNET_ID=$(az network vnet subnet show -g $RG --vnet-name vnet-smarthosp-$SUF -n snet-cae --query id -o tsv)
echo "== Container Apps environment (logs -> none: monitoring is Prometheus + Grafana)"
az containerapp env create -g $RG -n $CAE -l $LOC --logs-destination none --infrastructure-subnet-resource-id $SUBNET_ID \
   --enable-workload-profiles -o none

echo "== PostgreSQL Flexible Server (slowest step)"
az postgres flexible-server create -g $RG -n $PG -l $LOC --tier Burstable --sku-name Standard_B1ms --version 16 \
   --storage-size 32 --admin-user pgadmin --admin-password "$PG_PASSWORD" --public-access 0.0.0.0 --yes -o none
MYIP=$(curl -s ifconfig.me); az postgres flexible-server firewall-rule create -g $RG -n $PG -r dev-machine --start-ip-address $MYIP --end-ip-address $MYIP -o none
for db in identity patient doctor_staff appointment emr lab pharmacy billing bed_ward notification agents; do
  az postgres flexible-server db create -g $RG -s $PG -n $db -o none 2>/dev/null || az postgres flexible-server db create -g $RG -s $PG -d $db -o none
done

echo "== secrets -> Key Vault"
az keyvault secret set --vault-name $KV -n pg-password --value "$PG_PASSWORD" -o none
az keyvault secret set --vault-name $KV -n search-key --value "$(az search admin-key show -g $RG --service-name $SRCH --query primaryKey -o tsv)" -o none
az keyvault secret set --vault-name $KV -n storage-cs --value "$(az storage account show-connection-string -g $RG -n $ST -o tsv)" -o none
echo "DONE: PG=$PG.postgres.database.azure.com ACR=$ACR.azurecr.io CAE=$CAE KV=$KV SEARCH=https://$SRCH.search.windows.net"
