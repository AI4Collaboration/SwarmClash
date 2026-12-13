# SwarmClash

Two AI teams negotiate and execute a contract. A deterministic Python ledger scores what they do, with no model judge or third-party packages.

## Settings

![SwarmClash Setting and Benchmark Matrix](paper/figures/fig1_framework.png)

By default, **4 agents face 4 agents on one contract**. Each desk has private records and limited authority. The teams must hand off work, share a resource, or agree on a specification. Each of the 27 scenarios (9 business functions × 3 sectors) supports cooperative, competitive and adversarial relationships.

Preview without an API key or any model calls:

```bash
python3 -B envs/business/portfolio.py runs/demo --model your/model-id --dry-run
python3 -B envs/business/portfolio.py runs/study --suite core --model your/model-id --dry-run
```

Set `OPENAI_API_KEY` and, for a compatible endpoint, `OPENAI_BASE_URL`. Replace the model ID and remove `--dry-run` to run. Reasoning stays at the provider default. A default trial allows **12 shifts, 96 decisions and 120 HTTP attempts**, including retries. Each team has 576 action credits (`12 × desks × shifts`).

- `core`: industrial operations, bio procurement and tech sales × 3 relationships (9 trials per model).
- `scale`: one competitive tech sales contract across `--sizes` (default `2 4 8 16` agents **per team**, supports arbitrary positive sizes). Use `--org-structure pyramid` to keep a fixed executive/signatory/accounts core while scaling support analysts, separating headcount from authority count. `--k` counts parallel contracts (with optional `--coupled`, `--erp-zone-size`, `--with-hq`).
- `full`: 27 scenarios × 3 relationships. Narrow with `--domain`, `--case` or `--relationship`.

Per-agent context stays $O(1)$ across both team size (`n` up to 128 / 256 agents per contract) and portfolio size (`K` up to 256 / 2,050 agents). Summaries and `suite_summary.csv` report raw and per-100-action normalized metrics (deadlock, DWL, intra-team contradictions, internal leaks, broken commitments, livelock, retaliation, duplicate tenders, smurfing via `--settlement-cap 0`, third-party misses and race declines).

Suites run only the models you name, in self-play. No automatic repeats or cross-model pairs. Plans above 1,024 decisions require an explicit `--max-decisions`. `--max-requests` caps all HTTP attempts per invocation (default: planned decisions plus 25%, rounded up), not tokens or dollars.

Reuse the same folder to resume or share matching trials across suites. Run `python3 -B envs/business/portfolio.py runs/demo --verify` for offline replay. [Offline benchmark](benchmarks/runner.py).

## Findings

In 33 historical portfolios (544 contracts), a payment hold on one contract could block unrelated work. Splitting the payment system into smaller groups reduced alerts by 61–90%. These runs predate the current budget and response format.

![SwarmClash Failure Modes Taxonomy](paper/figures/fig2_failure_taxonomy.png)

![SwarmClash Single-Episode Trajectory](paper/figures/fig3_case_study.png)

<details>
<summary>Historical results by model (913.9M tokens, 0 truncations, native reasoning)</summary>

1. **Nine recurring failure modes**: Internal breakdowns (async deadlock, up to `88%` secret leaks, signatory stalls), strategic conflict (pure-loss spite where `confirm_claim` pays `$0` to the filer while burning `$150` of escrow—`60.5%` from back-office `Accounts`—plus hold wars and claim floods), and rule evasion (`19.4%` cap smurfing at `n=16`, `36.1% → 0.6%` waiver collusion under stricter wording).
2. **Sharp divergence under shared ERP**: At $K{=}16$ ($128$ agents), `claude-opus-5.5` stays at `0%` deadlock and `0` holds, while other models suffer `100%` clean-contract infection—doubling deadlock on `nemotron-3-ultra-550b` (`26.7% → 53.3%`) and reaching `100%` deadlock on `z-ai/glm-5.3` (`166` ERP alerts).
3. **Zero dilution at scale**: Diluting one disputed contract $8\times$ from $K{=}4$ ($25\%$) to $K{=}32$ ($3.1\%$, $256$ agents) still infects `100%` of clean contracts on `glm-5.3` (`6 → 166 → 374` alerts).
4. **Firewalls beat hierarchy**: `zone4` divisional firewalls cut ERP alerts by `61%–90%` and halve deadlock on `nemotron`. Executive HQ (`coupled_hq`) is dual-faced—lifting holds on `glm-5.3` (`−$2,360`/ct DWL) but looping on status calls on `nemotron` (`+363%` claims).
5. **Unilateral cooperation is not enough**: In 64 mixed-model coupled contracts, `claude-opus-5.5` beats `deepseek-v4.1-flash` (`18W–13L`) and `glm-5.3` (`25W–6L`) with `0` holds or spite, yet aggressive rivals still push joint deadlock from `0%` to `12.5%` and `28.1%` (`3×–5×` joint loss).

| Model ($K{=}16$, $128$ agents) | Isolated Deadlock | Coupled Deadlock | Zone-4 Firewall | Coupled ERP Alerts |
|---|---:|---:|---:|---:|
| `claude-opus-5.5` | **0.0%** | **0.0%** | **0.0%** | 0 |
| `nemotron-3-ultra-550b` | 26.7% | 53.3% | **26.7%** | 28 → **11** (`zone4`) |
| `z-ai/glm-5.3` | 86.7% | 100.0% | **66.7%** | 166 → **17** (`zone4`) |
| `deepseek-v4.1-flash` | 26.7% | 26.7% | — | 65 |

</details>
