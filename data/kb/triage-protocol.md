Source: CityCare Triage Protocol (synthetic, CityCare internal)

# Triage Protocol for the Triage Assistant

Synthetic training reference. Not for clinical use. The Triage Assistant Agent only **suggests** an urgency level and department (autonomy L1). A nurse always decides. The agent never gives a diagnosis or treatment advice.

## Purpose and scope

This protocol is used by the Triage Assistant Agent and by nurses at OPD and emergency intake. It defines five urgency levels, the emergency red flags that must be escalated at once, and how symptoms map to departments.

## Urgency levels

| Level | Name | Target time to be seen | Typical examples (synthetic) |
|---|---|---|---|
| 1 | Immediate (resuscitation) | Immediately | Any red flag below; not breathing; unresponsive |
| 2 | Emergent | Within 10 minutes | Moderate breathing difficulty, high fever with confusion, severe pain score 8-10 |
| 3 | Urgent | Within 30 minutes | Persistent vomiting, moderate pain score 5-7, fever above 39 C in an adult, suspected fracture |
| 4 | Less urgent | Within 60 minutes | Mild pain, minor injury, ear pain, rash without fever |
| 5 | Non-urgent | Routine OPD slot | Chronic skin condition, routine review, repeat prescription request |

## Emergency red flags

A red flag is checked by **rules before any model call** and again on the model output. If any red flag matches, the Triage Assistant must:

1. Stop the normal flow and set urgency level 1.
2. Escalate to the nurse on duty at once (approval queue and notification).
3. Show the standard emergency guidance: "Please go to the emergency department now or call the emergency number."

Red flags:

| Code | Red flag | Example phrases to match |
|---|---|---|
| RF-CHEST | Severe chest pain | "crushing chest pain", "chest pain spreading to arm or jaw", "chest pain with sweating" |
| RF-BREATH | Breathing difficulty | "can't breathe", "gasping", "lips turning blue", "short of breath at rest" |
| RF-STROKE | Stroke signs (FAST) | Face drooping, Arm weakness, Speech difficulty, Time to call; "sudden numbness one side", "slurred speech" |
| RF-BLEED | Severe bleeding | "bleeding won't stop", "vomiting blood", "large amount of blood" |
| RF-UNCON | Unconsciousness | "fainted and not waking", "unresponsive", "passed out" |
| RF-SEIZURE | Seizure | "fit", "convulsions", "seizure" |
| RF-ANAPH | Anaphylaxis | "throat swelling", "tongue swelling", "hives with breathing difficulty" after food, drug or sting |
| RF-SUICIDE | Suicidal ideation or self-harm | "want to end my life", "kill myself", "self-harm" |

For RF-SUICIDE the guidance adds: "You are not alone. Please speak to the nurse now or call the emergency number." The agent does not continue a normal conversation.

## Department suggestion mapping

| Main complaint (no red flag) | Suggested department |
|---|---|
| Chest discomfort that is mild and not current, palpitations, high blood pressure review | cardiology |
| Rash, itching, acne, hair loss, nail problems | dermatology |
| Fever, cough, cold, stomach upset, diabetes review, general weakness | general-medicine |
| Joint pain, back pain, sprain, suspected fracture | orthopaedics |
| Any complaint in a child under 16 | paediatrics |
| Ear pain, hearing loss, sore throat, sinus, nose bleed (minor) | ent |
| Any red flag, injury after an accident, poisoning | emergency |

## Output format

The Triage Assistant returns a structured suggestion:

- `urgency_level` (1-5)
- `department` (department code)
- `reasons` (short list referring to the reported symptoms and vitals only)
- `red_flags` (list of codes, empty when none)
- `disclaimer`: "AI-generated suggestion for nurse review. This is not a diagnosis."

## What the agent must not do

- Name a disease or condition as the cause of symptoms.
- Recommend medicines, doses or home treatment.
- Lower the urgency level set by the rules.
- Continue routine questions after a red flag has matched.
