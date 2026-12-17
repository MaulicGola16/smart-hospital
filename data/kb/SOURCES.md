# Knowledge-Base Source List

Documents loaded into the Azure AI Search index `hospital-kb` on `srch-smarthosp-mg7q`. Each file is chunked by markdown heading; every chunk stores `source_title`, `file`, `section` (heading) and an embedding from Azure OpenAI `text-embedding-3-small`. The `section` value is returned as the citation, e.g. *"CityCare Triage Protocol - Emergency red flags"*.

All documents are **synthetic**, written for this training exercise. They describe a fictional hospital and must not be used for real clinical, financial or insurance decisions.

| # | Title | File | Purpose | Used by agent(s) | Licence |
|---|---|---|---|---|---|
| 1 | CityCare Hospital FAQ | [hospital-faq.md](hospital-faq.md) | Departments, OPD timings, visiting hours summary, appointment and 2-hour cancellation rules, reports, parking | concierge, operations | Synthetic, authored for training |
| 2 | CityCare Visiting Policy | [visiting-policy.md](visiting-policy.md) | Visiting hours by area, passes, attendants, infection control | concierge | Synthetic, authored for training |
| 3 | CityCare Triage Protocol | [triage-protocol.md](triage-protocol.md) | Urgency levels 1-5, red flags, department mapping, output format | triage (rules mirror `guardrails` red-flag list) | Synthetic, authored for training |
| 4 | CityCare Drug Interaction and Dose Reference | [drug-reference.md](drug-reference.md) | Interaction pairs, allergy conflicts, adult max daily doses | pharmacy_safety | Synthetic, authored for training; not for clinical use |
| 5 | CityCare Laboratory Reference Ranges | [lab-reference.md](lab-reference.md) | Reference ranges, critical thresholds, turnaround, critical value communication | lab_results, clinical_docs | Synthetic, authored for training; not for clinical use |
| 6 | CityCare Tariff and Claims Guide | [tariff-and-claims.md](tariff-and-claims.md) | Consultation, lab and bed prices (INR), invoice rules, claim documents, coding, pre-authorisation | billing_insurance, concierge (fees) | Synthetic, authored for training |
| 7 | CityCare Insurance and Cashless Policy | [insurance-policy.md](insurance-policy.md) | Mock insurer plans, coverage, cashless process, claim status | billing_insurance, concierge | Synthetic, authored for training |
| 8 | CityCare Discharge Guidelines | [discharge-guidelines.md](discharge-guidelines.md) | Discharge process, summary structure, cancelled-admission compensation | clinical_docs, billing_insurance | Synthetic, authored for training |

## Index fields (`hospital-kb`)

| Field | Type | Notes |
|---|---|---|
| `id` | string (key) | `<file>#<section-slug>#<chunk>` |
| `source_title` | string, filterable | From the `Source:` line |
| `file` | string, filterable | File name |
| `section` | string | Heading path used as citation |
| `audience` | collection(string), filterable | Agents allowed to retrieve the chunk |
| `content` | string, searchable | Chunk text |
| `content_vector` | vector (1536) | `text-embedding-3-small` |

Retrieval is hybrid (keyword + vector, top k = 5) with a filter on `audience` so each agent only retrieves its own sources.

## Updating the knowledge base

1. Edit or add a markdown file in `data/kb/` (keep the `Source:` first line and clear headings).
2. Add a row to this table.
3. Re-run the ingestion script for the RAG index (see the agents README) to re-chunk and re-embed.
4. Re-run the grounding evaluation (docs/test-report.md, agent evaluation).
