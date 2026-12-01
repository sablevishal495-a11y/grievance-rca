# Grievance Root-Cause Intelligence & Repeat-Complaint Prevention

**Problem:** CM Helpline 181 closes complaints one ticket at a time, so the same broken hand pump, blocked drain or delayed pension comes back again and again. The aim is **fewer repeat complaints**, not just faster sorting of complaints.

**What this does:** It is an analytics layer for department officers. It finds grievance patterns that keep coming back, names the **likely service-delivery root cause**, explains *why* it was flagged, suggests a **preventive** intervention, and tracks whether that intervention actually lowered complaints.

> Decision support only. Nothing is ever done automatically to a complainant or an officer.

---

## How the brief maps to the build

| Brief requirement | Implementation | Where |
|---|---|---|
| Hindi/English NLP | Hindi/English normalisation (Devanagari digits, matras), language detection, explainable taxonomy classifier with matched-term evidence | `app/textproc.py`, `app/classifier.py` |
| Taxonomy mapping | 8 service categories → department, owner **role**, Lok Sewa-style service standard (days), root-cause hypotheses, preventive interventions, all in both English and Hindi. Kept as data, validated on load | `app/data/taxonomy.json`, `app/taxonomy.py` |
| Duplicate / near-duplicate detection | Character-shingle Jaccard (works for any script) plus a keyed complainant hash, compared only within the same (district, block, category) and a 30-day sliding window, so cost is O(n·w), not O(n²) | `app/analytics.py` |
| Root-cause clusters | (district, block, category, root cause) clusters with an **explainable priority score**: weighted repeat rate, closures without a lasting fix, reopenings, service-standard breaches, low satisfaction and volume. Each factor's contribution is shown | `app/analytics.py` |
| Resolution-quality signals | "Closed, then repeated" (closure without fix), reopen rate, SLA breach, satisfaction | `app/analytics.py` |
| Trend alerts | Weekly z-score against each cluster's own trailing baseline, with a variance floor so one stray complaint doesn't raise an alert. Each alert reports *days to detect* | `detect_spikes`, `build_alerts` |
| Geospatial dashboard | Block-level bubble map (size = volume, colour = repeat rate, ring = alert) plus a matching table for screen readers. No point locations | `static/js/views.js`, `/api/map` |
| Explainable summaries | **Google Gemini** writes an English + Hindi summary from aggregate statistics and redacted samples only. Output is re-redacted. If Gemini is unavailable, a deterministic template summary is used | `app/summarizer.py` |
| Officer feedback loop | Officers accept, reject or correct a root cause. A correction relabels the cluster's records and re-runs the analysis. Acceptance rate is tracked | `app/officer.py`, `POST /api/reviews` |
| Intervention tracking | Plan → in progress → done, with automatic before-vs-after impact (complaints per week and repeat rate, 4 weeks each side) | `app/impact.py`, `/api/interventions` |
| Speech-to-text only where consented | No STT engine is bundled. Ingest records carry `source` (`typed` or `speech_transcript`), and a transcript is **rejected unless `speech_consent` is true** | `app/schemas.py` |

### Success measures (all computed live)

| Measure | Where |
|---|---|
| Classification F1 | `/api/metrics/classification` (per class and macro). KPI tile |
| Root-cause review acceptance | `review_acceptance_rate` in `/api/overview` |
| Repeat complaint rate | KPI plus weekly trend line, and per cluster |
| Time to identify emerging issue | `days_to_detect` per alert, plus a median KPI |
| Action closure rate | `action_closure_rate` in `/api/overview` |

### Safety, legal and governance guardrails

- **Redaction at ingest.** Phone numbers, Aadhaar, PAN, e-mail addresses, long account numbers and names ("my name is…", "मेरा नाम…") are removed before anything is stored. Devanagari digits are handled. The raw text is never kept.
- **Complainant identity is never stored.** `citizen_ref` is turned into an HMAC with a secret salt. That links repeat callers without being reversible.
- **No adverse action.** No endpoint acts on a person. Owners are *roles* (for example "Executive Engineer, PHED"), not names. The LLM is told not to name or blame anyone. Shadow mode is on by default.
- **Audited model outputs.** Every summary, review, ingest and intervention goes into a hash-chained audit log (`/api/audit` shows `chain_valid`). Entries are also written as structured logs, which Cloud Run sends to Cloud Logging.
- **Aggregation.** The map and clusters work at block level only.

---

## Architecture

```
CM Helpline export (de-identified) ─► POST /api/grievances
                                        │ redact → detect language → classify → shingle
                                        ▼
                         GrievanceService (in-memory records)
                                        │ analyze(): repeats → clusters → scores → alerts
              ┌─────────────────────────┼──────────────────────────┐
              ▼                         ▼                          ▼
      Gemini summaries          Firestore (reviews,          Hash-chained audit
      (google-genai)            interventions)               → Cloud Logging
                                        ▼
                Officer dashboard (static HTML/JS, bilingual, accessible)
```

- **Backend:** FastAPI, Pydantic v2 (strict models, `extra="forbid"`, length limits)
- **Frontend:** vanilla ES modules with no third-party code or build step: `i18n`, `format` (pure helpers), `dom`, `api`, `charts`, `views`, `dialog`, `app`. Strict CSP (`default-src 'self'`). Data is written only through `textContent`/DOM APIs; a test fails the build if `innerHTML`, `eval` or similar appear
- **Google services:** Gemini via `google-genai` (AI Studio key or Vertex AI). Optional: Firestore (persistence), Cloud Run, Cloud Logging and Secret Manager
- **Hosting:** Vercel (FastAPI zero-config) or Cloud Run (Dockerfile included)

### Security

CSP, HSTS, X-Frame-Options DENY, nosniff, Referrer-Policy and Permissions-Policy are set on every response. Only the Swagger page (`/docs`) gets a relaxed CSP so its CDN bundle can load. Bulk ingest needs a bearer token, checked with a constant-time comparison. Stored records, reviews and interventions are capped in size. Write requests are rate-limited per client and request bodies are size-capped. The container runs as a non-root user. No secrets are kept in code; everything comes from environment variables or Secret Manager.

### Accessibility

Built to WCAG 2.1 AA: skip link, landmarks and section navigation, labelled form controls, `aria-live` status messages, a native `<dialog>` that returns focus when closed, visible focus ring, table alternatives for every chart, keyboard-operable map, `lang` switching between English and हिंदी, `prefers-color-scheme` and `prefers-reduced-motion` support.

---

## Performance (measured)

| Dataset | Ingest + full analysis | Peak memory | API p50 latency |
|---|---|---|---|
| 1,072 records (demo) | 0.76 s | 6 MB | 5–7 ms |
| 10,720 records (10×) | 2.9 s | 56 MB | 5–19 ms |

Repeat detection is O(n·w): it compares only within the same block and category, over a 30-day window. Each taxonomy term list has one combined regex that rejects non-matching categories in a single pass. Classification results and F1 reports are cached and recomputed only when the data changes. A stress test of 400 mixed concurrent requests on 16 threads gave 0 errors and an intact audit chain.

## Code layout

| Module | Responsibility |
|---|---|
| `app/main.py` | FastAPI routes, error mapping, ingest auth |
| `app/service.py` | Record set, cached analysis, queries, feedback-loop orchestration |
| `app/analytics.py` | Repeat detection, root-cause clusters and scoring, spike alerts |
| `app/classifier.py`, `app/taxonomy.py`, `app/textproc.py` | Hindi/English text processing and explainable classification |
| `app/redaction.py`, `app/records.py` | PII redaction and the ingest pipeline |
| `app/officer.py`, `app/impact.py` | Officer reviews and interventions, before/after impact |
| `app/summarizer.py` | Gemini summaries with model fallback and template fallback |
| `app/audit.py`, `app/security.py`, `app/repository.py` | Hash-chained audit, HTTP hardening, storage (memory or Firestore) |
| `app/data/*.json` | Bilingual taxonomy and synthetic-data templates (data, not code) |
| `static/js/*.js` | Dashboard ES modules |
| `tests/`, `tests/js/` | pytest suite (incl. WCAG markup checks) and Node unit tests |

## Run locally

```bash
python -m venv .venv
.venv/Scripts/activate          # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8080
# open http://localhost:8080   ·  API docs: http://localhost:8080/docs
```

Tests, lint and coverage:

```bash
pytest --cov=app                               # 78 tests (API, analytics, security, accessibility), ~97% coverage
node --test "tests/js/*.test.mjs"             # 20 frontend unit tests (Node 24, no dependencies)
ruff check app tests
mypy app --strict --ignore-missing-imports     # 0 errors
pylint app tests                               # 10.00/10
bandit -r app -q                               # 0 issues
pip-audit -r requirements.txt                  # 0 known vulnerabilities
```

### Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | – | Turns on Gemini summaries (AI Studio key) |
| `USE_VERTEX_AI` + `GOOGLE_CLOUD_PROJECT` | false | Use Gemini through Vertex AI with the service account instead of a key |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Model id. If it returns 404, the app tries `gemini-3.6-flash`, then `gemini-3.5-flash-lite` |
| `FIRESTORE_ENABLED` | false | Persist reviews and interventions to Firestore |
| `HASH_SALT` | random per process | Secret salt for complainant hashing. Set it from Secret Manager |
| `SHADOW_MODE` | true | Show the shadow-mode banner. Recommendations are not routed |
| `SEED_SAMPLE_DATA` | true | Load the synthetic demo dataset at start-up |
| `RATE_LIMIT_PER_MINUTE` | 60 | Write requests per client per minute |
| `INGEST_TOKEN` | – | Bearer token for `POST /api/grievances`. Bulk ingest is **disabled** if this is unset |
| `MAX_RECORDS` / `MAX_OFFICER_DOCS` | 50,000 / 2,000 | Memory caps. A request that would exceed them gets HTTP 507 |

## Deploy to Vercel (free, no card)

1. Push this folder to a public GitHub repository.
2. Get a free Gemini API key at <https://aistudio.google.com/apikey>.
3. On <https://vercel.com>, sign in with GitHub, choose **Add New → Project**, and import the repository. Vercel finds the FastAPI `app` in `app/main.py` on its own (Framework preset: FastAPI or Other; leave the build settings empty).
4. Under **Environment Variables**, add `GEMINI_API_KEY` (your key) and `HASH_SALT` (any long random string), then click **Deploy**.

`vercel.json` keeps tests out of the function bundle. Vercel functions are stateless, so each new instance reloads the demo dataset. Officer reviews and interventions live in memory per instance, which is fine for a demo. For durable storage, set `FIRESTORE_ENABLED=true` and add `google-cloud-firestore` to the requirements.

### Alternative: Google Cloud Run

```bash
gcloud run deploy grievance-rca --source . --region asia-south1 --allow-unauthenticated   --set-env-vars USE_VERTEX_AI=true,GOOGLE_CLOUD_PROJECT=$(gcloud config get-value project),GOOGLE_CLOUD_LOCATION=asia-south1   --set-secrets HASH_SALT=hash-salt:latest
```

## Demo data and pilot

The demo uses a **synthetic, de-identified** dataset: 5 pilot districts (Bhopal, Sehore, Vidisha, Raisen, Indore), 19 blocks, 16 weeks and about 1,070 complaints. Five failure patterns are planted in it:

1. **Ashta (Sehore):** chronic hand-pump breakdowns from repeat callers. Ranked #1.
2. **Ganjbasoda (Vidisha):** pipeline leakage that spikes in the last two weeks. Raises an **emerging alert**.
3. **Huzur (Bhopal):** drains "closed" in a day but blocked again (closure without fix).
4. **Begumganj (Raisen):** pension payment delays that break the 15-day service standard.
5. **Mhow (Indore):** repeated transformer failures.

**Pilot plan:** one department and 3–5 districts over 8–12 weeks. First run the analysis on de-identified historical exports (`POST /api/grievances`). Then run it in shadow mode, where officers review clusters and interventions but nothing is routed automatically. Current CM Helpline baseline figures should be requested from the department.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/meta` | Taxonomy, districts, departments, mode |
| GET | `/api/overview?department=&district=` | KPIs and weekly trend |
| GET | `/api/clusters` · `/api/clusters/{id}` | Ranked root-cause clusters, and detail for one |
| POST | `/api/clusters/{id}/summary` | Explainable Gemini/template summary (audited) |
| GET | `/api/alerts` · `/api/map` | Emerging alerts, block-level map data |
| POST | `/api/classify` | Redact, classify and find likely repeats for one complaint |
| POST | `/api/grievances` | Ingest de-identified records (max 2,000 per call; needs `Authorization: Bearer $INGEST_TOKEN`) |
| GET/POST | `/api/reviews` | Officer root-cause feedback |
| GET/POST/PATCH | `/api/interventions` | Track interventions and their impact |
| GET | `/api/metrics/classification` · `/api/audit` | F1 report, audit chain |
