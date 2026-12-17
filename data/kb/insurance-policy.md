Source: CityCare Insurance and Cashless Policy (synthetic, CityCare internal)

# Insurance and Cashless Treatment Policy

CityCare works with a mock insurer ("CareShield Mock Insurance") in the training system. No real insurer is connected.

## Accepted insurance

- Cashless treatment is available for patients with a valid CareShield Mock policy.
- Patients with other insurance pay first and claim reimbursement using the documents listed in the Tariff and Claims Guide.
- The insurance policy number is stored only in the Patient service and is masked in screens (last 4 characters shown). It is never sent in events or telemetry.

## Plans (synthetic)

| Plan | OPD cover per year (INR) | IPD cover per year (INR) | Room limit | Co-pay |
|---|---|---|---|---|
| Basic | 5,000 | 2,00,000 | general | 20 percent |
| Silver | 10,000 | 5,00,000 | semi-private | 10 percent |
| Gold | 25,000 | 10,00,000 | private | 0 percent |

If a patient chooses a room above the plan limit, the difference in bed charges and proportionate charges are paid by the patient.

## What is covered

- Consultations, laboratory tests and medicines prescribed during the covered visit or stay.
- Bed charges up to the room limit.
- Emergency care, subject to pre-authorisation within 24 hours.

## What is not covered (synthetic exclusions)

- Cosmetic dermatology procedures.
- Non-medical items (toiletries, attendant meals, parking).
- Treatment in the first 30 days of a new policy, except emergencies.

## Cashless process

1. Show the insurance card at admission or at OPD billing.
2. For planned admission, the billing officer requests pre-authorisation; approval is usually returned within 4 working hours (mock).
3. During the stay, charges accumulate on the IPD account.
4. At discharge, the Billing and Insurance Agent pre-checks the claim and lists any missing documents; the billing officer fixes gaps and approves submission.
5. The patient pays only co-pay, non-covered items and amounts above the plan limits.

## Claim status

| Status | Meaning |
|---|---|
| draft | Created, pre-check not yet passed |
| ready | Pre-check passed, waiting for billing officer approval |
| submitted | Sent to the mock insurer |
| approved / partially approved / rejected | Mock insurer decision |

## Explaining bills to patients

The Billing and Insurance Agent explains bills in plain language using only the invoice lines and this policy. It never estimates what the insurer will pay beyond the plan rules above and always says "final approval is made by the insurer".
