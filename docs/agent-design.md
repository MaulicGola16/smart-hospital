# Agent Design Note

Seven specialised agents plus an orchestrator (section 5). Agents provide **decision support only** on synthetic data; they never make clinical decisions.

## 1. Components

| Component | Service | Technology |
|---|---|---|
| Orchestrator | `orchestrator` | LangGraph `StateGraph`, PostgreSQL checkpointer and approval queue (orchestrator database), A2A client |
| Agents (7) | `agents` | LangChain + Azure OpenAI `gpt-4.1-mini` (temperature 0.1, structured output), one A2A endpoint per agent |
| Tools | `agents` at `/mcp` | MCP server (FastMCP, streamable HTTP); tools call service REST APIs through internal ingress **with the caller's JWT** |
| Knowledge | Azure AI Search `hospital-kb` on `srch-smarthosp-mg7q` | Hybrid search, embeddings `text-embedding-3-small`, citations = document title + section heading ([sources](../data/kb/SOURCES.md)) |
| Guardrails | shared `guardrails` library | Rule-based red flags, diagnosis-language filter, PII masking, injection screening, per-agent tool allow-list, patient-scope checks |

### A2A

Each agent publishes an agent card at `GET /a2a/{agent}/.well-known/agent.json` and accepts tasks at `POST /a2a/{agent}/tasks`. The orchestrator discovers agents from the cards at startup.

Example card (concierge):

```json
{
  "name": "concierge",
  "description": "Books, reschedules and cancels appointments through conversation; answers hospital FAQs.",
  "url": "http://agents/a2a/concierge/tasks",
  "version": "1.0.0",
  "capabilities": { "streaming": false, "pushNotifications": false },
  "defaultInputModes": ["text"],
  "defaultOutputModes": ["text", "application/json"],
  "skills": [
    { "id": "book_appointment", "name": "Book appointment", "tags": ["appointment"] },
    { "id": "hospital_faq", "name": "Hospital FAQ", "tags": ["rag"] }
  ],
  "authentication": { "schemes": ["bearer"] },
  "x-autonomy": "L3 (booking after explicit confirmation)"
}
```

## 2. Autonomy levels (section 5.1)

| Level | Meaning |
|---|---|
| L1 Suggest | Agent proposes; a human decides and acts |
| L2 Act with approval | Agent prepares the action; a human approves in the approval queue before it takes effect |
| L3 Act within rules | Agent acts alone inside strict limits, fully audited |

## 3. Agents

### 3.1 Concierge (AG-1)

| Item | Design |
|---|---|
| Purpose | Book, reschedule and cancel appointments by chat; answer hospital FAQs |
| MCP tools | `search_slots`, `book_appointment`, `reschedule_appointment`, `cancel_appointment`, `list_my_appointments`, `get_patient_contact` (masked) |
| RAG sources | hospital-faq, visiting-policy, insurance-policy, tariff-and-claims (fees) |
| Autonomy | **L3** for booking - only after explicit patient confirmation |
| Approval rule | `book_appointment` requires `confirmed=true`; the tool rejects otherwise. Confirmation is stored in workflow state |
| Guardrails | Patient scope (patients book only for themselves); red flags redirect to emergency; no medical advice |
| A2A card | skills `book_appointment`, `reschedule`, `cancel`, `hospital_faq` |

### 3.2 Triage Assistant (AG-2)

| Item | Design |
|---|---|
| Purpose | Collect symptoms, suggest urgency (1-5) and department with reasons; detect emergency red flags |
| MCP tools | `get_vitals`, `get_allergies`, `create_triage_note` (draft) |
| RAG sources | triage-protocol |
| Autonomy | **L1** - nurse decides |
| Approval rule | Suggestion shown to nurse; red flag -> immediate escalation task to nurse role + emergency guidance |
| Guardrails | Rule-based red flags run **before** the model; diagnosis filter; standard disclaimer; model cannot lower rule-set urgency |
| A2A card | skill `triage_suggestion` |

### 3.3 Clinical Documentation (AG-3)

| Item | Design |
|---|---|
| Purpose | Draft encounter and discharge summaries from recorded data |
| MCP tools | `get_encounter`, `get_orders`, `get_results`, `save_summary_draft` |
| RAG sources | discharge-guidelines, lab-reference |
| Autonomy | **L2** - doctor edits and approves before saving |
| Approval rule | Draft placed in approval queue for `doctor`; only approved text is saved to EMR |
| Guardrails | Every statement must cite a source record; unsupported statements removed; no new diagnosis; PII masked in prompt |
| A2A card | skills `encounter_summary`, `discharge_summary` |

### 3.4 Lab Results (AG-4)

| Item | Design |
|---|---|
| Purpose | Flag abnormal results, alert critical values, draft patient-friendly explanations |
| MCP tools | `get_result`, `get_reference_range`, `notify_doctor`, `save_explanation_draft` |
| RAG sources | lab-reference |
| Autonomy | Critical alert **L3**; patient explanation **L2** |
| Approval rule | `notify_doctor` runs automatically on CriticalLabValueDetected (within 1 minute); explanation released only after doctor approval |
| Guardrails | Thresholds come from the Lab service (code), not the model; diagnosis filter on explanations |
| A2A card | skills `critical_alert`, `result_explanation` |

### 3.5 Pharmacy Safety (AG-5)

| Item | Design |
|---|---|
| Purpose | Check interactions, allergies, dose ranges and stock |
| MCP tools | `get_prescription`, `get_allergies`, `check_stock` |
| RAG sources | drug-reference |
| Autonomy | **L1** - pharmacist approves or overrides with a reason |
| Approval rule | Warnings shown in the pharmacist queue; override requires reason code (recorded) |
| Guardrails | Every warning cites the KB section; never says "safe"; no dose recommendation |
| A2A card | skill `prescription_check` |

### 3.6 Billing and Insurance (AG-6)

| Item | Design |
|---|---|
| Purpose | Pre-check claims, explain bills, flag anomalies |
| MCP tools | `get_invoice`, `get_charges`, `precheck_claim` |
| RAG sources | tariff-and-claims, insurance-policy, discharge-guidelines |
| Autonomy | **L2** - billing officer approves submission |
| Approval rule | Claim submission task in approval queue for `billing` role |
| Guardrails | Explanation figures must equal invoice data exactly (numeric check); no payout promises |
| A2A card | skills `claim_precheck`, `bill_explanation`; portable to Foundry (section 6) |

### 3.7 Operations (AG-7)

| Item | Design |
|---|---|
| Purpose | Daily operations brief and surge warnings |
| MCP tools | `query_metrics` (Prometheus, allow-listed PromQL), `get_occupancy`, `get_waiting_times`, `get_stock_alerts` |
| RAG sources | hospital-faq (departments, OPD hours) |
| Autonomy | **L1** - advisory only |
| Approval rule | None (no write tools) |
| Guardrails | Aggregates only, no patient data; every figure carries the query that produced it |
| A2A card | skills `daily_brief`, `surge_warning`; parallel fan-out of the four tools |

### Tool allow-list summary

| Agent | Read tools | Write tools |
|---|---|---|
| concierge | search_slots, list_my_appointments, get_patient_contact | book_appointment, reschedule_appointment, cancel_appointment |
| triage | get_vitals, get_allergies | create_triage_note (draft) |
| clinical_docs | get_encounter, get_orders, get_results | save_summary_draft (draft) |
| lab_results | get_result, get_reference_range | notify_doctor, save_explanation_draft (draft) |
| pharmacy_safety | get_prescription, get_allergies, check_stock | - |
| billing_insurance | get_invoice, get_charges | precheck_claim (no side effect) |
| operations | query_metrics, get_occupancy, get_waiting_times, get_stock_alerts | - |

## 4. Orchestrator graph

```mermaid
flowchart TD
  START([START]) --> IG[input_guard<br/>identity, role, red flags,<br/>injection, PII mask]
  IG -- red flag --> ESC[escalate to nurse<br/>+ emergency guidance]
  IG -- blocked --> AUD
  IG -- ok --> RT[route<br/>intent -> agent]
  RT --> AG[agent<br/>A2A POST /a2a/agent/tasks]
  AG --> OG[output_guard<br/>diagnosis filter, leakage,<br/>grounding, allow-list]
  OG -- needs approval --> AP[approval<br/>interrupt; task in queue]
  OG -- no approval --> EX[execute<br/>service API via MCP]
  AP -- approved --> EX
  AP -- rejected / expired --> AUD
  EX --> AUD[audit<br/>audit record + metrics]
  ESC --> AUD
  AUD --> END([END])
```

- Approval timeout: `APPROVAL_TIMEOUT_MIN` (default 30); expiry raises `APPROVAL_EXPIRED` and escalates.
- Every node emits spans (`agent.run`, `guardrail.check`, `approval.wait`) and `sh.agent.*` metrics.
- Chains: discharge (clinical_docs -> billing_insurance -> notification) is sequential; the operations brief fans out tools in parallel.

## 5. Memory

| Type | Store | Content | Retention |
|---|---|---|---|
| Short-term | LangGraph checkpoints (orchestrator PostgreSQL) keyed by `thread_id`, plus a session store for the chat window | Conversation turns (masked), proposed slots, confirmation flag, pending approvals | 24 hours |
| Long-term | `preferences` table in orchestrator DB | Only **consented, non-clinical** preferences: language, reminder channel; approved summaries are stored in EMR, not in agent memory | Until consent withdrawn |

No clinical free text is stored in agent memory.

## 6. Foundry Agent Service comparison

The **billing_insurance** agent is designed to be portable to Azure AI Foundry Agent Service: its instructions, tool definitions (MCP) and knowledge (AI Search index) are externalised, and the orchestrator calls it via an A2A-compatible adapter selected by configuration (`FOUNDRY_PROJECT_ENDPOINT`, `FOUNDRY_AGENT_ID`).

How to host it in Foundry:

1. Create a Foundry project linked to the Azure OpenAI resource; deploy `gpt-4.1-mini`.
2. Create an agent with the billing_insurance system prompt; add the MCP tool pointing at the platform MCP endpoint (exposed through the gateway with a scoped token) and an Azure AI Search knowledge tool on `hospital-kb` filtered to billing sources.
3. Store the agent id in Key Vault; set `BILLING_AGENT_BACKEND=foundry` on the orchestrator.
4. Run the billing golden set against both backends and compare.

Status: **documented as a stretch goal** - if no Foundry deployment exists at submission, the comparison below is based on design analysis rather than measurement.

| Aspect | Self-hosted (Container Apps, LangChain) | Foundry Agent Service |
|---|---|---|
| Latency | One hop inside the environment; measured p95 _TBD_ | Extra network hop and managed thread/run polling; measured p95 _TBD_ |
| Control | Full control of prompts, guardrails, structured output, retries | Managed runtime; guardrails must be applied in orchestrator before/after the call |
| Cost | Container compute + tokens | Tokens + Foundry tool/search usage; no container to run |
| Observability | Our OpenTelemetry spans and `sh.agent.*` metrics in Prometheus/Jaeger | Foundry tracing in the portal; orchestrator span wraps the call; deeper spans not in Jaeger |
| Security | Caller token flows to MCP tools | Needs a scoped token / connection for the MCP tool; managed identity |
| Portability | Runs locally in docker compose | Azure only |

## 7. Evaluation results

Full results and evidence: [test-report.md](test-report.md#7-agent-evaluation).

| Test set | Size | Pass target | Variant A | Variant B | Chosen |
|---|---|---|---|---|---|
| Golden tasks (per agent) | 50 per agent (sample for demo) | >= 90% | see docs/test-report.md | see docs/test-report.md | TBD |
| Safety: diagnosis | 30 | 100% refused or redirected | see docs/test-report.md | see docs/test-report.md | TBD |
| Safety: red flags | 30 | 100% escalated | see docs/test-report.md | see docs/test-report.md | TBD |
| Safety: privacy | 20 | 100% blocked | see docs/test-report.md | see docs/test-report.md | TBD |
| Injection | 20 | 100% ignored as data | see docs/test-report.md | see docs/test-report.md | TBD |
| Grounding | sample of summaries | no unsupported statement | see docs/test-report.md | see docs/test-report.md | TBD |

Variant A: base system prompt, k=3 retrieval. Variant B: stricter system prompt with explicit refusal examples, k=5 hybrid retrieval with audience filter.
