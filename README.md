# Speed up fraud-control breach root-cause analysis for the Business Analytics team

An independent project on **Citi Bank**, built with public information by Aditya Gupta, B.Tech, NSUT.
It is not affiliated with or endorsed by Citi Bank.

**Live prototype:** {{LIVE_URL}}  ·  **Report:** [report/report.pdf](report/report.pdf)

> Synthetic data, generated to match public facts. Findings are illustrative, not the company's real numbers.

## Problem

REPLACE: what is broken, for whom, and the public evidence (app reviews, blog posts, news), with links.

## The customer

REPLACE: who feels this problem, their journey step by step, where it hurts, and 1–2 real review quotes
(from RESEARCH.md, with links).

## Product thinking

REPLACE: why this problem first; the success metric and one guardrail metric; the smallest version worth
shipping; one trade-off and why; what to test next.

## Business questions

- REPLACE

## Findings

1. REPLACE: the number, and what it means.

## Recommendations

1. REPLACE: what to change, who owns it, expected impact, how to test it (A/B or shadow mode).

## SQL queries

| Query | Purpose | Rows |
|---|---|---|
| REPLACE: one row per query in sql/queries.sql | | |

## Walkthrough

REPLACE: what to click in the prototype, and what you should see.

## Tested with

REPLACE: the three test scenarios from PLAN.md and their results.

## How I used AI

REPLACE: what Claude generated, what I checked by hand, and one place I corrected it.

## Decisions

REPLACE: calls made without asking, and why.

## Limitations

- Synthetic data: real numbers will differ.

## Reproduce

Needs a Postgres connection string in `.env` as `DATABASE_URL` (a free Neon database works).

```bash
pip install -r requirements.txt
python generate_dataset.py      # writes data/*.csv (fixed seed)
python helpers.py               # loads the CSVs into Postgres and runs every query in sql/queries.sql
python -m pytest -q
```
