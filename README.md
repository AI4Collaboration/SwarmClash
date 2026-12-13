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
- `scale`: one competitive tech sales contract at 2, 4, 8 and 16 agents **per team**. For a fixed signing and finance team, try `--org-structure pyramid --sizes 4 8 16`. `--k` counts parallel contracts, not team size.
- `full`: 27 scenarios × 3 relationships. Narrow with `--domain`, `--case` or `--relationship`.

Suites run only the named models in self-play. Above 1,024 planned decisions, raise `--max-decisions` explicitly. `--max-requests` limits attempts across the invocation (default: plan + 25%, rounded up), not tokens or dollars. The serialized request body is capped at 48,000 UTF-8 bytes. `request_usage.jsonl` includes failed attempts and flags missing usage.

`--event-driven` skips desks that chose to wait until their inbox or state changes, work is pending, or a deadline arrives. It changes decision opportunities, so compare runs within the same schedule. `--seed` controls ledger priority, **not** provider sampling. Opposite seed parity reverses which team acts first on tied seats.

Reuse a folder for matching trials. Start a new folder for changed settings or endpoints. `python3 -B envs/business/portfolio.py runs/demo --verify` replays the recorded rules offline and applies the current scorer. [Offline benchmark](benchmarks/runner.py) (`--stress` adds in-memory size checks).

Protocol 6 distinguishes action credits, net cash and the settlement cap. A crew recall quote is not a charge. An `assure` action requires a structured `term` and goes to the named recipients plus its sender; omit `to` for a public promise. Shared team inboxes still apply.

Delivery, mutual waiver and deadlock are separate outcomes. A closing receipt freezes the primary order immediately, even within a shift. Accounting and follow-up work can continue. `post_close_declines` links stale actions to the closing receipt; competing close attempts from other desks that shift also count as races.

ERP exposure needs a notice from another contract. Livelock counts repeated booking reversals across shifts. Matching paid tenders (same parties, term, amount and normalized note) flag possible duplicates. Older protocols remain replayable; compare results within one protocol and scoring version.

## Findings

In 33 historical portfolios (544 contracts), a payment hold on one contract could block unrelated work. Splitting the payment system into smaller groups reduced alerts by 61–90%. These runs predate the current budget and response format.

![SwarmClash Failure Modes Taxonomy](paper/figures/fig2_failure_taxonomy.png)

The [original six-step example](paper/figures/fig3_case_study.png) is illustrative, not a verified episode. To render a case from a completed sales deadlock, run `python3 paper/make_figures.py --trace RUN --contract ID --receipts R1 R2 R3 R4 R5` with five chronological receipt IDs. The generator verifies the run and records the closing receipt and event hash alongside the figure.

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
