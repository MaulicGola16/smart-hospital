# Event Catalogue

All domain events of the Smart Hospital Platform (case study section 4.2). Events are facts that already happened, named in the past tense, and are published to a single Azure Service Bus topic.

| Item | Value |
|---|---|
| Namespace | `sb-smarthosp-mg7q` (Standard tier) |
| Topic | `hospital-events` |
| Subscriptions | `notification`, `emr`, `lab`, `pharmacy`, `billing`, `agents`, `doctor` |
| Routing | SQL filter rule on the message application property `event_type` |
| Max delivery count | 5, then the message moves to the subscription dead-letter queue (DLQ) |
| Envelope schema | [`envelope.schema.json`](envelope.schema.json) (JSON Schema draft 2020-12) |
| Data schemas | [`schemas/<EventType>.schema.json`](schemas/) |
| Example envelopes | [`examples/<EventType>.json`](examples/) |

Locally (docker compose) the same envelope and topic/subscription names are used, so the code does not change between environments.

## 1. Catalogue

| Event | Producer | Consumers (subscription) | Key `data` fields |
|---|---|---|---|
| PatientRegistered | patient | billing, emr, notification | `patient_id`, `consent_recorded` |
| AppointmentBooked | appointment | notification, doctor (Doctor and Staff), agents (Operations) | `appointment_id`, `patient_id`, `doctor_id`, `slot`, `channel` |
| AppointmentRescheduled | appointment | notification, doctor, agents (Operations) | `appointment_id`, `patient_id`, `doctor_id`, `old_slot`, `slot` |
| AppointmentCancelled | appointment | notification, doctor, agents (Operations) | `appointment_id`, `patient_id`, `doctor_id`, `slot` |
| PatientCheckedIn | appointment | emr (opens encounter), agents (Operations) | `appointment_id`, `patient_id`, `time` |
| LabOrdered | emr | lab | `order_id`, `encounter_id`, `tests` |
| LabResultReady | lab | emr, notification, billing, agents (Lab Results) | `order_id`, `result_ref`, `abnormal` |
| CriticalLabValueDetected | lab | notification, agents (Lab Results) | `order_id`, `test`, `value`, `ordering_doctor_id` |
| PrescriptionIssued | emr | pharmacy, agents (Pharmacy Safety) | `prescription_id`, `items` |
| MedicationDispensed | pharmacy | billing, emr | `prescription_id`, `dispense_id`, `items` |
| StockBelowReorderLevel | pharmacy | notification, agents (Operations) | `drug_id`, `level`, `reorder_level` |
| EncounterClosed | emr | billing, agents (Clinical Documentation) | `encounter_id`, `services` |
| PatientAdmitted | bed-ward | billing, emr, notification, agents (Operations) | `admission_id`, `bed_id`, `ward` |
| PatientDischarged | bed-ward | billing, emr, notification, agents (Operations) | `admission_id`, `bed_id`, `status` |
| InvoiceGenerated | billing | notification | `invoice_id`, `amount`, `type` |
| PaymentReceived | billing | notification | `payment_id`, `invoice_id`, `amount` |

Billing also consumes LabResultReady (lab charges) in addition to the case-study table, because section 9 Phase 7 builds charges from EncounterClosed, LabResultReady, MedicationDispensed and PatientDischarged.

## 2. Subscription filters

Each consumer service owns one subscription. The default `$Default` TrueFilter rule is removed and replaced by one SQL rule:

| Subscription | Consumer | SQL filter (`rule-events`) |
|---|---|---|
| `notification` | notification service | `event_type IN ('AppointmentBooked','AppointmentRescheduled','AppointmentCancelled','PatientRegistered','LabResultReady','CriticalLabValueDetected','StockBelowReorderLevel','PatientAdmitted','PatientDischarged','InvoiceGenerated','PaymentReceived')` |
| `emr` | emr service | `event_type IN ('PatientRegistered','PatientCheckedIn','LabResultReady','MedicationDispensed','PatientAdmitted','PatientDischarged')` |
| `lab` | lab service | `event_type IN ('LabOrdered')` |
| `pharmacy` | pharmacy service | `event_type IN ('PrescriptionIssued')` |
| `billing` | billing service | `event_type IN ('PatientRegistered','EncounterClosed','LabResultReady','MedicationDispensed','PatientAdmitted','PatientDischarged')` |
| `agents` | agents service (Operations, Lab Results, Pharmacy Safety, Clinical Documentation) | `event_type IN ('AppointmentBooked','AppointmentRescheduled','AppointmentCancelled','PatientCheckedIn','LabResultReady','CriticalLabValueDetected','PrescriptionIssued','StockBelowReorderLevel','EncounterClosed','PatientAdmitted','PatientDischarged')` |
| `doctor` | doctor-staff service | `event_type IN ('AppointmentBooked','AppointmentRescheduled','AppointmentCancelled')` |

Example (Azure CLI, run by `infra/azure/provision.sh`):

```bash
az servicebus topic subscription rule create -g $RG --namespace-name sb-smarthosp-mg7q \
  --topic-name hospital-events --subscription-name lab -n rule-events \
  --filter-sql-expression "event_type IN ('LabOrdered')"
```

## 3. Envelope (section 4.3)

```json
{
  "event_id": "f3b10000-0000-0000-0000-000000000002",
  "event_type": "AppointmentBooked",
  "event_version": 1,
  "occurred_at": "2026-12-17T09:11:22Z",
  "producer": "appointment-service",
  "correlation_id": "c-8842",
  "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e0002-00f067aa0ba902b7-01",
  "patient_ref": "p_7f3a92",
  "data": { "appointment_id": "A-1021", "patient_id": "P-1001", "doctor_id": "D-17", "slot": "2026-12-18T10:30:00+05:30" }
}
```

| Field | Rule |
|---|---|
| `event_id` | UUID, also used as Service Bus `message_id`; consumers store it in `processed_events` |
| `event_type` | Also copied to the application property `event_type` for filtering |
| `event_version` | Bumped only for breaking changes |
| `correlation_id` | Copied from the `x-correlation-id` request header |
| `traceparent` | W3C trace context; the consumer starts its `event.consume` span as a child |
| `patient_ref` | HMAC-SHA256 pseudonym (`PATIENT_REF_HMAC_KEY` from Key Vault); never a name |
| `data` | Identifiers and references only; validated against the per-type schema |

## 4. Reliability rules

1. **Transactional outbox** - every producer writes the business row and an `outbox` row in the same PostgreSQL transaction. A relay thread in the same service polls unsent rows (`status='pending'`), publishes them with `message_id=event_id` and `application_properties={"event_type": ...}`, then marks them `sent`. Metric: `sh.events.published`, outbox backlog gauge.
2. **Idempotent consumers** - consumers insert `event_id` into a `processed_events` table in the same transaction as the side effect; a duplicate key means the event was already handled and the message is completed without effect.
3. **Retries and dead-lettering** - transient failures abandon the message (Service Bus redelivers with backoff); after 5 deliveries the message is dead-lettered. Envelope or schema validation failures are dead-lettered immediately with reason `SCHEMA_INVALID`. Metric `sh.events.dead_lettered` drives the *Dead-letter messages* alert. DLQ messages are inspected and replayed with the re-drive endpoint.
4. **Versioning** - additive fields keep `event_version`; breaking changes publish a new version alongside the old one until consumers migrate.
5. **No clinical free text** - lab values appear only in `CriticalLabValueDetected` as a numeric value with test code (required for the one-minute alert); all other results are referenced by `result_ref`.

## 5. Contract tests

Contract tests load `envelope.schema.json` and the per-type schema and validate:

- every file in `examples/` (producer side), and
- every event a producer writes to its outbox in unit tests (producer side), and
- the fields each consumer reads (consumer side).

Quick manual check:

```bash
python -c "import json,jsonschema,glob; env=json.load(open('events/envelope.schema.json'));
[jsonschema.validate(json.load(open(f)), env) for f in glob.glob('events/examples/*.json')]; print('ok')"
```
