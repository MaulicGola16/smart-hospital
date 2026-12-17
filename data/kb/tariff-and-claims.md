Source: CityCare Tariff and Claims Guide (synthetic, CityCare internal)

# Tariff and Claims Guide

All prices are synthetic, in Indian Rupees (INR), and include taxes. They are used by the Billing service to build invoices and by the Billing and Insurance Agent to explain bills and pre-check claims.

## Consultation fees

| Service code | Department | First visit (INR) | Follow-up within 7 days (INR) |
|---|---|---|---|
| CONSULT-CARD | cardiology | 900 | 450 |
| CONSULT-DERM | dermatology | 700 | 350 |
| CONSULT-GM | general-medicine | 500 | 250 |
| CONSULT-ORTH | orthopaedics | 800 | 400 |
| CONSULT-PAED | paediatrics | 600 | 300 |
| CONSULT-ENT | ent | 600 | 300 |
| CONSULT-EMER | emergency | 1,200 | - |

## Laboratory test prices

| Test code | Test | Price (INR) |
|---|---|---|
| CBC | Complete blood count (HB, WBC, PLT) | 350 |
| HB | Haemoglobin only | 150 |
| K | Potassium | 250 |
| GLU | Glucose (random) | 120 |
| TROP | Troponin I | 1,500 |
| CREAT | Creatinine | 300 |

Stat (urgent) processing adds 50 percent to the test price.

## Bed charges per day

| Ward | Bed per day (INR) | Includes |
|---|---|---|
| general | 1,500 | Bed, nursing, basic meals |
| semi-private | 3,000 | Bed, nursing, meals, shared attendant bed |
| private | 5,500 | Bed, nursing, meals, attendant bed, TV |
| icu | 12,000 | Bed, ICU nursing, monitoring |

A day is counted from 12:00 to 12:00. Admission and discharge on the same day is charged as one day.

## Medicines

Medicines are charged at the synthetic catalogue price per unit dispensed (MedicationDispensed event). Returned unopened medicines are credited.

## Invoice rules

- OPD invoice: consultation plus any tests and medicines from the same encounter; generated on EncounterClosed.
- IPD invoice: bed days, tests, medicines and procedures from admission to discharge; generated on PatientDischarged.
- Each invoice line carries the service code, quantity, unit price and the source event id.
- Invoice totals must reconcile: sum of lines minus discounts equals the amount due.

## Claim pre-check rules

The Billing and Insurance Agent runs these checks and lists every missing item **before** the billing officer submits a claim (autonomy L2: officer approves submission).

### Required documents - OPD claim

1. Itemised OPD invoice.
2. Doctor's prescription or consultation note reference.
3. Lab reports for every billed lab test.
4. Valid insurance policy number on the patient record (mock insurer).
5. Patient consent for sharing data with the insurer.

### Required documents - IPD claim

1. Itemised IPD invoice.
2. Pre-authorisation approval number (mandatory for IPD).
3. Admission note and approved discharge summary.
4. Lab and imaging reports for every billed test.
5. Pharmacy dispense records for billed medicines.
6. Valid insurance policy number and patient consent.

### Coding rules

- Every invoice line must have a valid service code from this guide.
- Each billed test must link to a lab order on the same encounter or admission.
- Bed-day count must match admission and discharge dates.
- Duplicate lines (same service code and source event id) are rejected.
- Consultation and follow-up codes cannot both be billed for the same visit.

### Pre-authorisation for IPD

- Planned admissions need pre-authorisation from the insurer before admission.
- Emergency admissions must request pre-authorisation within 24 hours of admission.
- Claims without a pre-authorisation number are flagged **Missing pre-authorisation** and must not be submitted.
