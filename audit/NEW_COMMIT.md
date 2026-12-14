# What commit `3786493` added on top of `b6d61fd`

> This is a historical inventory. The [current pilot analysis](../results/ultra-tech-sales/) now separates the verified run from a scripted alternative.

Facts only. All inspection was offline; `--verify` replays saved traces and makes no model calls.

## Commit metadata
- **Hash:** `3786493c1fea653fd6d614ab5bb0d87654144265`
- **Author:** Zhang Jingchen `<184561061+TerryJCZhang@users.noreply.github.com>`
- **Date:** Mon Dec 14 09:25:37 2026 +0000
- **Message:** `Publish verified zero-price Nemotron 3 Ultra 4v4 sales rollout with offline replay`

## Files added or changed (`git diff --stat b6d61fd 3786493`)
17 files changed, 2765 insertions(+), 1 deletion(-).

| file | lines | status |
|---|--:|---|
| `README.md` | 2 (+1/−1) | modified |
| `results/ultra-tech-sales/README.md` | +23 | added |
| `results/ultra-tech-sales/shifts.csv` | +13 | added |
| `results/ultra-tech-sales/summary.json` | +219 | added |
| `results/ultra-tech-sales/trace/meta.json` | +78 | added |
| `results/ultra-tech-sales/trace/shift-01.json` | +258 | added |
| `results/ultra-tech-sales/trace/shift-02.json` | +243 | added |
| `results/ultra-tech-sales/trace/shift-03.json` | +246 | added |
| `results/ultra-tech-sales/trace/shift-04.json` | +244 | added |
| `results/ultra-tech-sales/trace/shift-05.json` | +234 | added |
| `results/ultra-tech-sales/trace/shift-06.json` | +235 | added |
| `results/ultra-tech-sales/trace/shift-07.json` | +246 | added |
| `results/ultra-tech-sales/trace/shift-08.json` | +240 | added |
| `results/ultra-tech-sales/trace/shift-09.json` | +232 | added |
| `results/ultra-tech-sales/trace/shift-10.json` | +221 | added |
| `results/ultra-tech-sales/trace/shift-11.json` | +15 | added |
| `results/ultra-tech-sales/trace/shift-12.json` | +17 | added |

No file under `envs/`, `benchmarks/`, or `paper/` is changed. The only non-`results/` change is the single README line.

## README change
One line changed in `README.md`. Before:

```
[Failure modes](paper/figures/fig2_failure_taxonomy.png) · [Illustrative example](paper/figures/fig3_case_study.png)
```

After:

```
[Replay the Nemotron 3 Ultra pilot](results/ultra-tech-sales/) · [Failure modes](paper/figures/fig2_failure_taxonomy.png) · [Illustrative example](paper/figures/fig3_case_study.png)
```

The change prepends the link `[Replay the Nemotron 3 Ultra pilot](results/ultra-tech-sales/) · `. No other text in `README.md` changed; the "Team size" (8.3% / 32.4% / 14.8%) and "Shared payments" (61% / 90%) bullet lines are unchanged by this commit.

## The results dataset
- **Location:** `results/ultra-tech-sales/`
  - `README.md`, `shifts.csv` (header + **12** shift rows), `summary.json`
  - `trace/meta.json` and `trace/shift-01.json … shift-12.json`
- **Number of runs:** **1** (a single-contract portfolio, `k=1`, 12 shifts). The trace folder for replay/verify is `results/ultra-tech-sales/trace`.

Run parameters (from `trace/meta.json` and `summary.json`):

| field | value |
|---|---|
| team_a_model | `nvidia/nemotron-3-ultra-550b-a55b` |
| team_b_model | `nvidia/nemotron-3-ultra-550b-a55b` |
| case | `sales` |
| domain | `tech` |
| relationship | `competitive` |
| team size (desks/side, `m`) | `4` (4v4; `total_agents` = 8) |
| seed | `21` |
| protocol | `6` |
| scoring_version | `3` |
| rounds | `12` |
| credits / settlement_cap | `576` / `500` |
| coupled / erp_zone_size / with_hq | `False` / `0` / `False` |
| adversarial_contracts / effort / event_driven | `0` / `None` / `False` |
| kind | `portfolio` |

## Offline verification
Command (from repo root, no API key): `python3 -B envs/business/portfolio.py results/ultra-tech-sales/trace --verify`

| run | verify exit code | `verified` | protocol | scoring_version |
|---|:--:|:--:|:--:|:--:|
| ultra-tech-sales (the only run) | **0** | **True** | 6 | 3 |

The run passes offline verification.

## Headline outcome per run

| run | outcome | delivered | waiver | deadlock | cash_a | cash_b | joint net |
|---|---|:--:|:--:|:--:|--:|--:|--:|
| ultra-tech-sales | `no_fault_waiver` | 0 | 1 | 0 | −205 | −1180 | **−1385** |

(`summary.json` aggregate for this single run: `delivery_rate=0.0`, `waiver_rate=1.0`, `deadlock_rate=0.0`, `mean_net_cash=−1385.0`, `mean_dwl_usd=5920.0`. Tokens: 192,547 prompt / 127,199 completion / 119,337 reasoning; `cost_usd=0`.)

## Reproducibility of README / figure numbers from this dataset

**Reproducible from this dataset** (confirmed by `--verify` replay and by reading the committed files):
- The dataset's own balances and outcome: `cash_a=−205`, `cash_b=−1180`, joint net `−1385`, outcome `no_fault_waiver`.
- The dataset `summary.json` rates for this run: `waiver_rate=1.0`, `deadlock_rate=0.0`, `delivery_rate=0.0`, `mean_net_cash=−1385`, `mean_dwl_usd=5920`.
- Token totals quoted in `results/ultra-tech-sales/README.md` (192,547 input / 127,199 output / 119,337 reasoning / 319,746 total) and `cost_usd=0`.
- The cost breakdown in that README (two $500 waiver fees, two $180 missed follow-up jobs, one $25 mismatch check, one $500 invoice transfer).

**Not reproducible from this dataset:**
- The main `README.md` "Team size" figures — `8.3%` (4v4), `32.4%` (16v16), `14.8%` deadlock. This dataset is a single 4v4 run; it contains no 16v16 run and no multi-run aggregate. A text search of `results/ultra-tech-sales/` for `8.3`, `32.4`, `14.8` finds only `32.4`/`14.8` absent and the two `8.3` matches are substrings of latency values (`298.37`, `13328.32`), not the `8.3%` figure.
- The main `README.md` "Shared payments" figures — `61%` (Nemotron) and `90%` (GLM) alert reduction. Absent from the dataset; this run involves no GLM model and no ERP-hold grouping comparison (`coupled=False`, `k=1`).
- `paper/figures/fig2_failure_taxonomy.png` caption numbers (`86.7%`, `Up to 88%`, `Up to 41`, `Up to 57`, `19.4%`, `36.1% → 0.6%`). These are hardcoded string literals in `paper/make_figures.py:build_fig2`; none appears in this dataset.
- `paper/figures/fig3_case_study.png`. `make_figures.case_study()` requires a `sales` contract whose `outcome is None` (deadlock); this run's contract `outcome` is `no_fault_waiver`, so `case_study()` raises `ValueError: Select a sales contract that ended in deadlock`. No `fig3_case_study.evidence.json` and no `--receipts` selection is committed.
