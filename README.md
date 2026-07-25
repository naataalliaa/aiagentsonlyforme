# Autonomous Digital Product Intelligence Platform

Implementation of the spec: Milestones 0-4 are fully functional against real Neon + Claude —
research, intelligence scoring (with financial forecasts feeding the CEO's decision),
human-gated CEO review (with a niche-diversification gate and periodic re-review of
already-approved projects), and (once approved) ideation -> risk screening (hard block on
high severity) -> content -> a real generated thumbnail image (Stability AI), a real
multi-page print-ready PDF (ReportLab), and — when the product genuinely calls for it —
a real Excel/Word/EPUB file too, all bundled into one ZIP (agents/file_rendering.py) ->
QA-gated revision -> listing copy -> launch pricing -> a human-approved,
dry-run-by-default publish attempt. Agents 10, 13, 14, 16, 19
are still structural skeletons — correct function signatures and output schemas,
`NotImplementedError` until a later milestone (5-7) builds them out, since they need real
sales/customer/traffic data that only exists once something is actually live on a
marketplace. Agent 5 (Portfolio Management) stays a stub too for the same reason, though
its niche-concentration concept is informally covered pre-launch by the CEO's
diversification gate. See each agent's docstring in `agents/` for which milestone
activates it.

Also built: automated backups + collector health/repair, a retry-then-escalate policy on
every pipeline step (not just QA), a workflow throughput report, and a scheduled digest —
see "Operations" below.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Fill in DATABASE_URL (Neon connection string) and ANTHROPIC_API_KEY.
# Fill in STABILITY_API_KEY too if you want Design & Visual Production to generate real
# thumbnail images (get one at https://platform.stability.ai/account/keys) — without it,
# that agent fails loudly rather than silently skipping the image.
# Generate ENCRYPTION_KEY with:
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

python main.py migrate   # applies db/schema.sql to Neon — safe to re-run
```

## Running it

```bash
python main.py pipeline-once           # one research -> score -> forecast -> CEO-review pass
python main.py product-pipeline-once   # one ideation -> risk -> ... -> publish-attempt pass
python main.py maintenance-once        # backup + collector health/repair + throughput report
python main.py digest-once             # generate today's digest (saved under digests/)
python main.py scheduler               # everything on a loop (pipeline every 30min, maintenance/digest daily)
python main.py dashboard               # UI at http://127.0.0.1:8420
```

Run the scheduler and the dashboard in two separate terminals. Everything the scheduler
does shows up in the dashboard: opportunities discovered, their scores and forecasts,
pending CEO/publish/risk recommendations awaiting your approve/reject, the product
pipeline (concept -> content -> design -> QA -> listing), budget spend per agent, saved
artifacts, the daily digest, and the full decision log.

## Operations

- **Retry policy**: every pipeline step (scoring, forecasting, ideation, risk screening,
  product drafting, design, QA, SEO) retries up to `MAX_STEP_RETRY_ATTEMPTS` (2) times
  before giving up on that item for the pass. On final failure it creates a deduplicated
  approval (`orchestrator/workflow.py::_escalate_step_failure`) rather than silently
  dropping the item or spamming the queue on every subsequent pass.
- **Backups**: `agents/data_infrastructure.py::run_backup()` runs `pg_dump` against
  `DATABASE_URL` and keeps the last 7 backups under `backups/` (pruned as plain file
  housekeeping, not a business record — doesn't conflict with "nothing is deleted").
- **Collector health**: each integration (Etsy, Reddit, etc.) has a circuit breaker;
  `check_collector_health()` detects a tripped one and resets it so the next scheduled
  call gets a fresh attempt. A real credential/endpoint problem still needs a human —
  this only clears transient blips.
- **Throughput report**: `agents/orchestration.py::throughput_report()` — workflow status
  distribution and how many completed in the trailing 24h, logged to the decision log.
- **CEO in-flight review**: periodically re-checks already-approved opportunities that
  have hit a downstream blocker (risk hold, QA escalation) and can recommend cancelling
  — routed through a human-confirmed approval, same as everything else with real
  consequences.
- **Niche diversification gate**: `config/approval_thresholds.yaml`'s
  `diversification_niche_share_cap` stops the CEO from auto-routing more approvals in a
  niche that already dominates the in-flight pipeline.
- **Development capacity ceiling**: `max_concurrent_in_development` in the same config
  file caps how many opportunities can be simultaneously approved and in development.
  At capacity, the CEO holds every candidate without even spending an LLM call — checked
  once per pass since approving new work doesn't free up capacity until a human actually
  decides on the resulting approval.
- **Seasonal urgency**: Market Research tags a seasonal opportunity with a target month
  and a recommended development lead time; the CEO computes the real runway remaining
  and boosts ranking (and explicitly flags it as URGENT in its reasoning) once that
  runway shrinks to the recommended lead time or below — so a good seasonal idea doesn't
  quietly miss its window sitting in the queue.
- **Launch pricing**: `agents/pricing_strategy.py` recommends a launch price once SEO
  drafts listing copy, using the financial forecast and comparable historical prices —
  the price shows up right in the publish-approval reason so you see it alongside the
  listing. Post-launch price *testing* stays unbuilt (needs live conversion data).
- **Credential expiry watch**: `check_credential_expiry()` alerts (via a deduplicated
  approval) when a stored marketplace token is nearing `expires_at`. It can't actually
  refresh the token — that needs each marketplace's OAuth refresh flow — but it makes
  sure an expiring token surfaces to you instead of silently breaking Publishing later.

### How a product actually gets made (Milestone 4)

Once you approve an opportunity in `/approvals`, the next `product-pipeline-once` (or
scheduler tick) will, in order: draft a differentiated concept (Innovation & Ideation) ->
draft real content (Product Development) -> Design & Visual Production generates a real
thumbnail image via Stability AI (requires `STABILITY_API_KEY`, ~$0.03/image), renders a
real multi-page print-ready PDF via ReportLab (no extra API/cost — pure local layout),
and decides — based on what the product actually is, not "because it's possible" — whether
an Excel workbook, Word document, and/or EPUB ebook add real value too
(`agents/file_rendering.py`, all local libraries, no extra cost). Everything generated
gets bundled into one ZIP for delivery -> run it through Quality Assurance, which is a
*real gate*: fail twice and it escalates to a human approval instead of looping forever ->
once QA passes, draft marketplace listing copy (SEO) -> recommend a launch price (Pricing
Strategy) -> request your approval to publish. Approving a listing only auto-publishes if
that marketplace's OAuth credentials exist AND `DRY_RUN_PUBLISHING=false` (see below) —
otherwise it's marked "manual publish required" or "dry run complete." Either way, every
generated file (PDF, image, Excel/Word/EPUB if applicable, and the ZIP) is downloadable
right from `/products`.

## Safety defaults

- `KILL_SWITCH_ENGAGED=true` in `.env` halts every LLM call platform-wide.
- `DRY_RUN_PUBLISHING=true` (the default) means an approved listing logs exactly what
  *would* be published instead of calling the marketplace — independent of whether real
  OAuth credentials exist. Set it to `false` only when you're actually ready to go live.
- Each agent has a daily USD spend cap in `config/budget_limits.yaml`; it stops
  calling Claude for the day once hit.
- No opportunity is auto-approved — the CEO agent only ever creates a row in
  `approvals`, which you decide on from the dashboard.
- Market Research runs against Reddit (real, read-only, needs `REDDIT_CLIENT_ID` etc.)
  and Etsy trending search (mocked until `ETSY_API_KEY` is set). Without any
  credentials, both fall back to clearly-labeled mock signals so the full pipeline
  is exercisable today.

## Marketplace credentials

Etsy/Gumroad/Payhip OAuth tokens go in the encrypted `credentials` table, never in
`.env` or in the decision log:

```bash
python scripts/store_credential.py etsy '{"access_token": "...", "refresh_token": "..."}'
```

Publishing & Distribution itself (`agents/publishing_distribution.py`) is real and
approval-gated, but the actual marketplace API call only succeeds once real OAuth
credentials exist — building the authorization-code redirect flow per marketplace is
still its own piece of work (see `integrations/etsy.py` etc. for what's real vs.
stubbed today, and Section 5.3 of the spec for which marketplaces can even be
automated: KDP/Creative Market/TPT cannot, by platform design).

## Tests

```bash
pytest                              # fast, free — no API calls
pytest --run-golden                 # + golden-output eval tests (spec Section 5.9) — real, billed API calls
```

`tests/test_scoring.py` covers pure scoring logic with no external dependencies.
`tests/test_db_smoke.py` writes and reads a real row — it auto-skips if `DATABASE_URL`
isn't set yet. `tests/golden/` are fixed-input, human-reviewed-expectation checks against
real Claude calls (market intelligence scoring range/reasoning, QA correctly failing an
obviously broken product and passing a clean one, CEO not approving a clearly bad
opportunity) — re-run these whenever you change a prompt, to catch silent quality
regressions rather than just silent breakage.

## Layout

```
agents/         one module per spec Agent 1-20, plus pdf_rendering.py (ReportLab, local, no API)
core/           shared LLM wrapper, budget/kill-switch/dry-run guardrails, credential encryption
db/             schema.sql, connection, query helpers
integrations/   marketplace/research/image API wrappers (real where credentialed, mocked otherwise)
orchestrator/   pipeline driver + APScheduler loop (spec's "Agent 20" in practice) + digest.py
dashboard/      FastAPI + server-rendered HTML control panel
config/         budget_limits.yaml, approval_thresholds.yaml
scripts/        one-off ops scripts (credential storage)
backups/        pg_dump output, last 7 kept (gitignored)
digests/        generated daily digests (gitignored)
```
