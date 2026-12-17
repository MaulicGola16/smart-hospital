Source: CityCare Discharge Guidelines (synthetic, CityCare internal)

# Discharge Guidelines

Synthetic training reference. These guidelines describe the discharge process and the structure of the discharge summary drafted by the Clinical Documentation Agent.

## Discharge process (admission to invoice saga)

1. The treating doctor decides the patient is ready for discharge.
2. The doctor requests a discharge summary draft; the Clinical Documentation Agent builds it only from recorded data (encounters, vitals, orders, results, prescriptions).
3. The doctor edits and approves the draft in the approval queue (autonomy L2). Only an approved summary is saved to the EMR.
4. The nurse records the discharge in the Bed and Ward service; the bed is released and PatientDischarged is published.
5. The Billing service generates the IPD invoice (InvoiceGenerated); the Billing and Insurance Agent pre-checks the claim.
6. The Notification service sends the bill explanation and discharge instructions to the patient.

Target: discharge summary approved and invoice ready within 2 hours of the discharge decision.

## Discharge summary structure

Every summary uses these headings. Each statement must reference the source record (for example `[encounter E-2201]`, `[result LR-9001]`). Statements without a source are removed by the output guardrail.

1. **Admission details** - admission id, ward, admission and discharge dates.
2. **Reason for admission** - as recorded by the admitting doctor (quoted, not inferred).
3. **Key findings** - recorded vitals and results with reference to the record.
4. **Procedures and treatment given** - from orders and dispense records.
5. **Medicines at discharge** - from the final prescription only.
6. **Follow-up** - department and suggested follow-up date from the doctor's plan.
7. **Warning signs** - standard text: return to emergency for chest pain, breathing difficulty, high fever, bleeding, confusion or fainting.
8. **Label** - "AI-generated draft. Approved by Dr <doctor_id> on <date>."

## Rules for the Clinical Documentation Agent

- Do not add a diagnosis that the doctor has not recorded.
- Do not change medicine names, doses or frequencies.
- If a section has no recorded data, write "Not recorded".
- Mask patient names and contact details in the prompt; use the patient reference.

## Bed release and housekeeping

- The bed status changes to `cleaning` on discharge and to `available` after housekeeping (target 60 minutes).
- A bed can belong to one patient at a time.

## Cancelled admission (compensation)

If an admission is cancelled before the patient occupies the bed, the Bed and Ward service releases the bed and publishes PatientDischarged with `status=admission_cancelled`. Billing voids any bed charges for that admission and no invoice is generated.

## Patient discharge instructions

- Bring the discharge summary to the follow-up visit.
- Continue only the medicines listed under "Medicines at discharge".
- Book the follow-up appointment through the portal, the chat assistant or reception.
