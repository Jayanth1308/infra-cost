# Infrastructure cost

[![ci](https://github.com/Jayanth1308/infra-cost/actions/workflows/ci.yml/badge.svg)](https://github.com/Jayanth1308/infra-cost/actions/workflows/ci.yml) ![python](https://img.shields.io/badge/python-3.12-blue) ![license](https://img.shields.io/badge/license-MIT-green)

One monthly view of infrastructure spend across GCP, DigitalOcean and bare metal. Every cost is split by service, environment and component; anything that can't be traced to a service is listed. The view includes month-over-month movers and right-sizing candidates from real utilisation. A short written summary goes on top, which Claude can optionally reword under a check that it invents no numbers.

> **About this repo.** This is a public, runnable example of the approach behind an AI-assisted FinOps dashboard I built at work. It is not that system, which stays private. Everything in `sample/` is synthetic: the projects, machines and amounts are made up.

## The problem it solves

Spend for one platform was spread over three bills: GCP, DigitalOcean and a bare-metal provider. Each bill was grouped by what was bought (cores, disks, droplets), not by the service it runs. So:

- "Why did the bill go up?" took an afternoon in three consoles and a spreadsheet.
- Untagged resources disappeared into the total, and nobody owned them.
- Right-sizing conversations started from opinions, not from the machine's actual p95.

## How it works

```
GCP billing export (BigQuery) ─┐
DigitalOcean invoice CSV ──────┼─▶ CostLine ─▶ allocate ─▶ report ─▶ report.json ─▶ dashboard / Markdown
bare-metal CSV (reviewed) ─────┘     (net of     (labels,     (by service,   │
                                      credits)    then rules)  env, movers,   └─▶ summary: template, or Claude
Prometheus p95 utilisation ───────────────────────────────────▶ right-sizing       checked against the facts
```

| Piece | What it does |
|---|---|
| [`costview/sources/`](costview/sources/) | One loader per provider. GCP credits (sustained-use, committed-use) are kept apart from list cost. Mixed currencies are refused rather than summed. |
| [`allocation.yaml`](allocation.yaml) + [`allocate.py`](costview/allocate.py) | Labels and tags first. Then ordered regex rules on provider, account, resource and SKU fill only the dimensions still missing. Whatever is left is **unallocated**, never spread across services by guesswork. |
| [`report.py`](costview/report.py) | Totals, breakdowns, month-over-month change per service, "movers" above a threshold, and the unallocated lines with their amounts. |
| [`rightsize.py`](costview/rightsize.py) | Joins p95 CPU and memory to what each machine costs. The verdict is *down*, *up* (running hot), *not enough data* or *leave it*. Savings are labelled as estimates, and nothing is resized. |
| [`summary.py`](costview/summary.py) | A deterministic summary, plus optional `--ai` wording by Claude, explained below. |
| [`web.py`](costview/web.py) | Read-only dashboard over `report.json`; it needs no cloud credentials. |
| [`.github/workflows/monthly-report.yml`](.github/workflows/monthly-report.yml) | On the 3rd of each month it pulls the BigQuery export (Workload Identity Federation, no key file) and the DigitalOcean invoices, builds the report and keeps it as an artifact. |

### The AI summary, and why it is fenced in

The report is plain data, and the summary is written from a small "facts" object built from it. Without `--ai`, a template writes it. With `--ai`, Claude rewords the same facts for engineering leads. Some rules apply:

- The model sees only the facts JSON. It gets no billing rows and no credentials.
- Every number in the answer must match a number in the facts, allowing rounding to whole units. If it doesn't, for example a total someone added up or a "you could save 20%", the answer is discarded and the template is used. The reason is recorded in `summary.source`.
- A refusal, a truncated answer, missing credentials or an API error also fall back to the template. The report itself never depends on the model.

The model is `claude-opus-5-5` at low effort (a short rewording task). Server-side refusal fallback is on. Set `COSTVIEW_MODEL` to use a different model.

## Try it on the sample data

```bash
pip install -r requirements.txt

python -m costview report \
  --gcp sample/gcp-billing.jsonl \
  --digitalocean sample/do-invoice-2026-10.csv --digitalocean sample/do-invoice-2026-11.csv \
  --baremetal sample/baremetal.csv \
  --utilisation sample/utilisation-2026-11.csv \
  --out report.json --markdown report.md

python -m costview serve --report report.json   # http://127.0.0.1:8080
```

The sample month shows each case the tool handles:

- a new archive node and a new bare-metal validator, which make RPC and validators the top movers;
- internet egress and a stray staging VM that no rule covers, listed under *Needs an owner*;
- two oversized RPC machines and one Prometheus server;
- a validator running at 93% memory;
- an archive node with only 9 days of data, which is not judged yet.

For the AI summary: `pip install -r requirements-ai.txt`, set `ANTHROPIC_API_KEY`, and add `--ai`.

`--max-unallocated-pct 5` makes the command exit 1 when too much cost has no owner. CI uses it, so a new untagged resource fails the build, not the next budget review.

## Run it for real

1. Turn on the [detailed Cloud Billing export to BigQuery](https://cloud.google.com/billing/docs/how-to/export-data-bigquery). Give a service account `roles/bigquery.dataViewer` on the export dataset and `roles/bigquery.jobUser` on the project, and federate it with this repository.
2. Set the `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_BILLING_SERVICE_ACCOUNT` and `GCP_BILLING_TABLE` variables. Optionally add a read-scoped `DIGITALOCEAN_TOKEN` and an `ANTHROPIC_API_KEY`.
3. Keep `inventory/baremetal.csv` up to date as servers are added and removed. Add `inventory/utilisation-YYYY-MM.csv` from the queries in [docs/utilisation.md](docs/utilisation.md).
4. Label resources with `service`, `env` and `component`. Add `allocation.yaml` rules for what can't be labelled, such as DigitalOcean.

The dashboard image (`Dockerfile`) serves a mounted `report.json`. Cost data is internal, so run it behind an identity-aware proxy.

## Tests

`python -m unittest discover -s tests -t .` (no network, no API key):

- each loader, including credits, flat and nested GCP columns, currency mismatch, missing columns and bad months;
- allocation order: labels win, rules fill only gaps, unmatched lines stay unallocated;
- the totals reconcile: every dollar is in exactly one service, environment and provider;
- movers, the first month with no comparison, and the unallocated gate;
- right-sizing verdicts, using net cost after credits;
- the AI path with a stand-in client: the request shape, an accepted answer, and fallback on invented numbers, arithmetic the facts don't contain, a refusal, truncation and missing credentials;
- the dashboard and JSON endpoint.
