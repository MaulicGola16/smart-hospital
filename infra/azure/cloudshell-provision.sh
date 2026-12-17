# ===== Smart Hospital - Phase 2 Azure foundation. Paste into Azure Cloud Shell (Bash). ~10-12 min =====
RG=Azure; LOC=westus; SUF=mg7q
ACR=acrsmarthosp$SUF; ID=id-smarthosp-$SUF; KV=kv-smarthosp-$SUF; ST=stsmarthosp$SUF; SRCH=srch-smarthosp-$SUF
PG=pg-smarthosp-$SUF; CAE=cae-smarthosp-$SUF; VNET=vnet-smarthosp-$SUF
PG_PASSWORD="Sh$(openssl rand -hex 10)Aa9"
az account set -s 01ebc39d-a18d-4030-a585-9257e2b2d7e8
echo "== ACR + identity"; az acr create -g $RG -n $ACR --sku Basic -l $LOC -o none
az identity create -g $RG -n $ID -l $LOC -o none
ID_PRINCIPAL=$(az identity show -g $RG -n $ID --query principalId -o tsv)
echo "== Key Vault"; az keyvault create -g $RG -n $KV -l $LOC --enable-rbac-authorization true -o none
KV_ID=$(az keyvault show -g $RG -n $KV --query id -o tsv)
ME=$(az ad signed-in-user show --query id -o tsv)
az role assignment create --assignee-object-id $ME --assignee-principal-type User --role "Key Vault Secrets Officer" --scope $KV_ID -o none
az role assignment create --assignee-object-id $ID_PRINCIPAL --assignee-principal-type ServicePrincipal --role "Key Vault Secrets User" --scope $KV_ID -o none
az role assignment create --assignee-object-id $ID_PRINCIPAL --assignee-principal-type ServicePrincipal --role AcrPull --scope $(az acr show -n $ACR --query id -o tsv) -o none
echo "== Storage + AI Search"; az storage account create -g $RG -n $ST -l $LOC --sku Standard_LRS --min-tls-version TLS1_2 --allow-blob-public-access false -o none
az search service create -g $RG -n $SRCH -l $LOC --sku free -o none || az search service create -g $RG -n $SRCH -l $LOC --sku basic -o none
echo "== VNet + Container Apps env (Prometheus/Grafana for monitoring, no Log Analytics)"
az network vnet create -g $RG -n $VNET -l $LOC --address-prefixes 10.60.0.0/16 -o none
az network vnet subnet create -g $RG --vnet-name $VNET -n snet-cae --address-prefixes 10.60.0.0/23 --delegations Microsoft.App/environments -o none
SUBNET_ID=$(az network vnet subnet show -g $RG --vnet-name $VNET -n snet-cae --query id -o tsv)
az containerapp env create -g $RG -n $CAE -l $LOC --logs-destination none --infrastructure-subnet-resource-id $SUBNET_ID --enable-workload-profiles -o none
echo "== PostgreSQL Flexible Server (slowest step)"
az postgres flexible-server create -g $RG -n $PG -l $LOC --tier Burstable --sku-name Standard_B1ms --version 16 --storage-size 32 --admin-user pgadmin --admin-password "$PG_PASSWORD" --public-access 0.0.0.0 --yes -o none
az postgres flexible-server firewall-rule create -g $RG -n $PG -r dev-machine --start-ip-address 103.180.110.216 --end-ip-address 103.180.110.216 -o none
for db in identity patient doctor_staff appointment emr lab pharmacy billing bed_ward notification agents; do az postgres flexible-server db create -g $RG -s $PG -n $db -o none 2>/dev/null || az postgres flexible-server db create -g $RG -s $PG -d $db -o none; done
echo "== secrets -> Key Vault"; sleep 20
az keyvault secret set --vault-name $KV -n pg-password --value "$PG_PASSWORD" -o none
az keyvault secret set --vault-name $KV -n search-key --value "$(az search admin-key show -g $RG --service-name $SRCH --query primaryKey -o tsv)" -o none
az keyvault secret set --vault-name $KV -n storage-cs --value "$(az storage account show-connection-string -g $RG -n $ST -o tsv)" -o none
az keyvault secret set --vault-name $KV -n jwt-secret --value "$(openssl rand -hex 32)" -o none
az keyvault secret set --vault-name $KV -n patient-ref-hmac-key --value "$(openssl rand -hex 32)" -o none
echo "== grant the dev-machine CLI user read on secrets"; echo "DONE"; az resource list -g $RG --query "[?contains(name,'$SUF')].{name:name,type:type}" -o table
