Source: CityCare Drug Interaction and Dose Reference (synthetic, CityCare internal)

# Drug Interaction and Dose Reference

> **Synthetic training reference, not for clinical use.** The values in this document were written for a training exercise. They are simplified and must never be used to prescribe, dispense or advise on real medicines. The Pharmacy Safety Agent uses this document only to raise warnings for a pharmacist, who decides.

## How the Pharmacy Safety Agent uses this reference

- For every PrescriptionIssued event the agent checks each pair of items, each item against the patient's recorded allergies, and each dose against the adult maximum daily dose below.
- Every warning cites this document and the section heading (for example "Drug Interaction and Dose Reference - Interaction table").
- The pharmacist approves, adjusts, or overrides with a reason code. The agent never changes a prescription.

## Drug list

| Drug code | Drug | Class | Synthetic adult max daily dose |
|---|---|---|---|
| DRG-WARF | Warfarin | Anticoagulant | 10 mg (dose individualised by INR) |
| DRG-ASP | Aspirin | Antiplatelet / NSAID | 4,000 mg (analgesic use); 75-150 mg antiplatelet |
| DRG-IBU | Ibuprofen | NSAID | 2,400 mg |
| DRG-PARA | Paracetamol | Analgesic | 4,000 mg (2,000 mg in liver disease) |
| DRG-AMOX | Amoxicillin | Penicillin antibiotic | 3,000 mg |
| DRG-MET | Metformin | Antidiabetic (biguanide) | 2,550 mg |
| DRG-LIS | Lisinopril | ACE inhibitor | 80 mg |
| DRG-ATOR | Atorvastatin | Statin | 80 mg |
| DRG-CLAR | Clarithromycin | Macrolide antibiotic | 1,000 mg |
| DRG-OME | Omeprazole | Proton pump inhibitor | 40 mg (higher only on specialist advice) |
| DRG-INS | Insulin (regular) | Insulin | Individualised; no fixed maximum, check units per kg |

## Interaction table

| Drug A | Drug B | Severity | Synthetic warning text |
|---|---|---|---|
| Warfarin | Aspirin | Major | Increased bleeding risk. Avoid combination unless specifically intended; pharmacist to confirm with prescriber. |
| Warfarin | Ibuprofen | Major | Increased bleeding risk and gastrointestinal bleeding. Prefer paracetamol for pain; confirm with prescriber. |
| Warfarin | Clarithromycin | Major | Clarithromycin may increase warfarin effect (raised INR). Confirm with prescriber; INR monitoring advised. |
| Warfarin | Paracetamol | Minor | Regular high doses may raise INR. Note for prescriber. |
| Warfarin | Omeprazole | Minor | May slightly increase warfarin effect. Note for prescriber. |
| Clarithromycin | Atorvastatin | Major | Raised statin levels; risk of muscle damage (myopathy). Statin is usually paused during the course; confirm with prescriber. |
| Aspirin | Ibuprofen | Moderate | Ibuprofen may reduce the antiplatelet effect of low-dose aspirin and increases stomach bleeding risk. |
| Ibuprofen | Lisinopril | Moderate | NSAIDs can reduce the blood-pressure effect and affect kidney function. Check creatinine if long term. |
| Metformin | Insulin | Moderate | Additive glucose lowering; risk of low blood glucose. Check monitoring plan. |
| Lisinopril | Insulin | Minor | ACE inhibitors may increase insulin sensitivity. Note for prescriber. |

Pairs not listed in this table are reported as "No interaction found in the synthetic reference" - the agent must not say "safe".

## Allergy rules

| Recorded allergy | Conflicting drugs | Severity | Synthetic warning text |
|---|---|---|---|
| Penicillin-class allergy | Amoxicillin (and any other penicillin) | Contraindicated | Amoxicillin is a penicillin. Do not dispense without prescriber review of an alternative. |
| Penicillin-class allergy | Cephalosporins (not in this list) | Caution | Possible cross-reactivity; pharmacist review. |
| Aspirin / NSAID allergy | Aspirin, Ibuprofen | Contraindicated | Avoid NSAIDs; prescriber review required. |
| Macrolide allergy | Clarithromycin | Contraindicated | Prescriber review required. |

## Dose check rules

- If a single prescribed daily dose exceeds the adult maximum above, raise a **Dose above reference maximum** warning.
- For patients under 16 the agent does not calculate doses; it raises **Paediatric dose - pharmacist check required**.
- For insulin the agent never suggests a dose; it raises **Insulin - verify units with prescriber** when the order has no unit or route.

## Stock check

The agent calls `check_stock` for each item. If stock is below the reorder level, it adds an informational note; the Pharmacy service publishes StockBelowReorderLevel separately.
