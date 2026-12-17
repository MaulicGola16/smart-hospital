#!/usr/bin/env bash
# ===== Smart Hospital - Phase 10: deploy to Azure Container Apps. Run in Azure Cloud Shell (Bash). ~10 min =====
# Images must already be in ACR (scripts/push_images.sh or the deploy workflow). Secrets come from Key Vault via the
# user-assigned managed identity. Only gateway, web-ui and grafana get external ingress; everything else is internal.
RG=${RG:-Azure}; SUF=${SUF:-mg7q}; TAG=${TAG:-v1}
ACR=acrsmarthosp$SUF.azurecr.io; CAE=cae-smarthosp-$SUF; KV=kv-smarthosp-$SUF; PGHOST=pg-smarthosp-$SUF.postgres.database.azure.com
ID_ID=$(az identity show -g $RG -n id-smarthosp-$SUF --query id -o tsv)
KVU=https://$KV.vault.azure.net/secrets
PGPW=$(az keyvault secret show --vault-name $KV -n pg-password --query value -o tsv)
RMQPW=$(az keyvault secret show --vault-name $KV -n rabbitmq-password --query value -o tsv)
az postgres flexible-server db create -g $RG -s pg-smarthosp-$SUF -n orchestrator -o none 2>/dev/null || az postgres flexible-server db create -g $RG -s pg-smarthosp-$SUF -d orchestrator -o none

KVSECRETS="jwt=keyvaultref:$KVU/jwt-secret,identityref:$ID_ID hmac=keyvaultref:$KVU/patient-ref-hmac-key,identityref:$ID_ID aoai=keyvaultref:$KVU/aoai-key,identityref:$ID_ID search=keyvaultref:$KVU/search-key,identityref:$ID_ID"
COMMON_ENV="SERVICE_URL_TEMPLATE=http://{name} JWT_SECRET=secretref:jwt PATIENT_REF_HMAC_KEY=secretref:hmac RABBITMQ_URL=secretref:amqp LOKI_URL=http://loki PROMETHEUS_URL=http://prometheus GIT_SHA=$TAG LOG_LEVEL=INFO BROKER=rabbitmq"

app() {  # app <name> <image> <target-port> <ingress> <db or -> [extra env...]
  local name=$1 image=$2 port=$3 ingress=$4 db=$5; shift 5
  local secrets="$KVSECRETS amqp=amqp://hospital:$RMQPW@rabbitmq:5672/%2F"
  local envs="SERVICE_NAME=$name $COMMON_ENV $*"
  if [ "$db" != "-" ]; then secrets="$secrets dburl=postgresql://pgadmin:$PGPW@$PGHOST/$db?sslmode=require"; envs="$envs DATABASE_URL=secretref:dburl"; fi
  echo "== $name"
  az containerapp create -g $RG -n $name --environment $CAE --image $ACR/$image:$TAG \
    --registry-server $ACR --registry-identity $ID_ID --user-assigned $ID_ID \
    --target-port $port --ingress $ingress --min-replicas 1 --max-replicas 3 --cpu 0.5 --memory 1.0Gi \
    --scale-rule-name http-concurrency --scale-rule-type http --scale-rule-http-concurrency 50 \
    --secrets $secrets --env-vars $envs -o none
}

echo "== rabbitmq (TCP ingress, internal)"
az containerapp create -g $RG -n rabbitmq --environment $CAE --image $ACR/rabbitmq:3.13 \
  --registry-server $ACR --registry-identity $ID_ID --user-assigned $ID_ID \
  --transport tcp --target-port 5672 --exposed-port 5672 --ingress internal --min-replicas 1 --max-replicas 1 \
  --cpu 0.5 --memory 1.0Gi --secrets "rmq=$RMQPW" --env-vars RABBITMQ_DEFAULT_USER=hospital RABBITMQ_DEFAULT_PASS=secretref:rmq -o none

for s in identity patient appointment lab pharmacy billing notification; do app $s $s 8000 internal $s \
  $( [ $s = lab ] || [ $s = pharmacy ] || [ $s = billing ] || [ $s = notification ] && echo SERVICEBUS_SUBSCRIPTION=$s ); done
app doctor-staff doctor-staff 8000 internal doctor_staff SERVICEBUS_SUBSCRIPTION=doctor
app bed-ward bed-ward 8000 internal bed_ward
app emr emr 8000 internal emr SERVICEBUS_SUBSCRIPTION=emr
app agents agents 8000 internal agents KB_DIR=/app/kb AOAI_ENDPOINT=https://foundry-m.cognitiveservices.azure.com/ AOAI_API_KEY=secretref:aoai \
    CHAT_DEPLOYMENT=gpt-4.1-mini EMBED_DEPLOYMENT=text-embedding-3-large SEARCH_ENDPOINT=https://srch-smarthosp-$SUF.search.windows.net \
    SEARCH_KEY=secretref:search SEARCH_INDEX=hospital-kb
app orchestrator orchestrator 8000 internal orchestrator SERVICEBUS_SUBSCRIPTION=agents APPROVAL_TIMEOUT_MIN=30
app gateway gateway 8000 external - GATEWAY_RATE_LIMIT_PER_MINUTE=600

echo "== web-ui"
az containerapp create -g $RG -n web-ui --environment $CAE --image $ACR/web-ui:$TAG --registry-server $ACR \
  --registry-identity $ID_ID --user-assigned $ID_ID --target-port 8080 --ingress external --min-replicas 1 \
  --cpu 0.25 --memory 0.5Gi --env-vars GATEWAY_URL=http://gateway -o none

echo "== monitoring: prometheus, alertmanager, blackbox, loki (internal), grafana (external)"
mon() { az containerapp create -g $RG -n $1 --environment $CAE --image $ACR/$1:$TAG --registry-server $ACR \
  --registry-identity $ID_ID --user-assigned $ID_ID --target-port $2 --ingress $3 --min-replicas 1 --max-replicas 1 \
  --cpu 0.5 --memory 1.0Gi -o none; }
mon prometheus 9090 internal; mon alertmanager 9093 internal; mon blackbox 9115 internal; mon loki 3100 internal
mon grafana 3000 external

echo "DONE"
for a in gateway web-ui grafana; do echo "$a: https://$(az containerapp show -g $RG -n $a --query properties.configuration.ingress.fqdn -o tsv)"; done
az containerapp list -g $RG --query "[?properties.environmentId!=null && contains(properties.environmentId,'$CAE')].{name:name,status:properties.runningStatus}" -o table
