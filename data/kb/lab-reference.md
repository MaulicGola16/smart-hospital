Source: CityCare Laboratory Reference Ranges (synthetic, CityCare internal)

# Laboratory Reference Ranges and Critical Values

> Synthetic training reference, not for clinical use. The ranges below are simplified adult values written for the training system. The Lab service applies the same thresholds in code; the Lab Results Agent cites this document in explanations.

## How results are flagged

- **Normal**: inside the reference range.
- **Abnormal (L or H)**: outside the reference range but not critical. LabResultReady is published with `abnormal=true`.
- **Critical (LL or HH)**: at or beyond the critical threshold. The Lab service publishes CriticalLabValueDetected and the Lab Results Agent alerts the ordering doctor within one minute (autonomy L3). The doctor must acknowledge the alert.

## Reference table

| Test code | Test | Unit | Reference range (adult) | Critical low | Critical high |
|---|---|---|---|---|---|
| HB | Haemoglobin (part of CBC) | g/dL | Male 13.0-17.0; Female 12.0-15.5 | < 7.0 | > 20.0 |
| WBC | White blood cell count (part of CBC) | x10^9/L | 4.0-11.0 | < 2.0 | > 30.0 |
| PLT | Platelet count (part of CBC) | x10^9/L | 150-400 | < 50 | > 1000 |
| K | Potassium | mmol/L | 3.5-5.1 | < 2.8 | > 6.2 |
| GLU | Glucose (random) | mg/dL | 70-140 | < 40 | > 450 |
| TROP | Troponin I | ng/mL | < 0.04 | - | > 0.5 |
| CREAT | Creatinine | mg/dL | 0.6-1.3 | - | > 4.0 |

## Complete blood count (CBC)

A CBC order (test code CBC) returns HB, WBC and PLT. Each component is flagged separately. The CBC result is abnormal if any component is abnormal, and critical if any component is critical.

## Turnaround targets

| Priority | Target from sample collection to result |
|---|---|
| stat | 60 minutes |
| urgent | 2 hours |
| routine | 6 hours |

The metric `sh.lab.turnaround_ms` measures order-to-result time by test group.

## Critical value communication

1. Lab technician enters the result; the Lab service detects the critical threshold.
2. CriticalLabValueDetected is published (outbox) and consumed by the agents and notification subscriptions.
3. The Lab Results Agent notifies the ordering doctor at once and records delivery (`sh.lab.critical_alerts{status="sent"}`).
4. The doctor acknowledges in the portal (`status="acknowledged"`). If not acknowledged within 15 minutes the "Critical lab alert late" alert fires and the clinical lead is paged.

## Patient-friendly explanations

- The Lab Results Agent drafts a short explanation using only the result, the reference range and this document.
- The draft is placed in the approval queue; it is released to the patient only after the doctor approves (autonomy L2).
- Explanations never name a diagnosis. Standard wording: "This value is outside the usual range. Your doctor will explain what it means for you."
