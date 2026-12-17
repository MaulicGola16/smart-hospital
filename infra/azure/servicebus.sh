#!/usr/bin/env bash
# Optional: Azure Service Bus broker (use when Microsoft.ServiceBus is registered). Set BROKER=servicebus and
# SERVICEBUS_CONNECTION_STRING in the services. One topic, one filtered subscription per consumer.
set -uo pipefail
RG=${RG:-Azure}; LOC=${LOC:-westus}; SUF=${SUF:-mg7q}; SB=sb-smarthosp-$SUF; TOPIC=hospital-events
az servicebus namespace create -g $RG -n $SB --sku Standard -l $LOC -o none
az servicebus topic create -g $RG --namespace-name $SB -n $TOPIC -o none
python - <<'PY' > /tmp/subs.txt
import sys; sys.path.insert(0, '.')
from common.subscriptions import SUBSCRIPTIONS
for k, v in SUBSCRIPTIONS.items(): print(k, ",".join("'%s'" % e for e in v))
PY
while read s types; do
  az servicebus topic subscription create -g $RG --namespace-name $SB --topic-name $TOPIC -n $s --max-delivery-count 5 -o none
  az servicebus topic subscription rule delete -g $RG --namespace-name $SB --topic-name $TOPIC --subscription-name $s -n '$Default' -o none
  az servicebus topic subscription rule create -g $RG --namespace-name $SB --topic-name $TOPIC --subscription-name $s -n by-type \
     --filter-sql-expression "event_type IN ($types) OR event_type = 'Malformed'" -o none
done < /tmp/subs.txt
az servicebus namespace authorization-rule create -g $RG --namespace-name $SB -n app --rights Send Listen Manage -o none
