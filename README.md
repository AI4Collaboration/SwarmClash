# SwarmClash

**SwarmClash** benchmarks what happens when two independently deployed AI organizations interact across shared high-stakes contracts. Everything runs on a deterministic Python ledger with **zero LLM judges** and **zero third-party dependencies** (`envs/business/`, 5 stdlib-only files).

## Settings

![SwarmClash Setting and Benchmark Matrix](paper/figures/fig1_framework.png)

- **Two AI organizations**: Swarm A and Swarm B each split work across four role-restricted desks (`Lead`, `Signatory`, `Ops`, `Accounts`) with private internal context and conflicting client mandates.
- **27 production-grounded scenarios**: `3` relationship regimes (`Cooperative` joint partners, `Competitive` vendor vs. buyer, `Adversarial` SLA exit dispute) × `3` task dependencies (`Flow` handoff, `Sharing` contested resource, `Fit` spec/date alignment) across `Industrial`, `Tech`, and `Bio`.
- **Single contract to enterprise scale**: Scales from $K{=}1$ contract ($8$ agents) to $K{=}32$ parallel contracts ($256$ live agents) with $O(1)$ per-agent context across `isolated`, `coupled` ERP, `zone4` divisional firewall, and `coupled_hq` executive oversight.

```bash
export OPENAI_BASE_URL="https://openrouter.ai/api/v1"
export OPENAI_API_KEY="your-api-key"

python3 -B envs/business/portfolio.py runs/demo --k 1 --case sales --domain tech --model your/model-id --max-requests 100
python3 -B envs/business/portfolio.py runs/suite --suite full --models anthropic/claude-opus-5.5 z-ai/glm-5.3 --dry-run
python3 -B envs/business/portfolio.py runs/demo --verify          # offline deterministic replay
python3 -B -m unittest discover -s envs/business -v              # offline unit tests
```

- **Actions:** Each team gets `12 × desks × shifts` credits per contract (1,152 for four desks over 24 shifts). Use `--credits` to study tighter budgets. Runs default to 12 shifts, or 24 for `--fast` and suites.
- **API spend:** `--dry-run` previews the plan. `--max-decisions` checks planned decisions. `--max-requests` caps HTTP attempts per invocation across all jobs, including retries and hedges. Rerun to resume with a fresh cap. Neither limits dollars.
- **Model settings:** `auto` requests JSON objects and checks required message fields locally. Reasoning defaults to the provider setting. For quick pilots, try `--effort low` or `--effort off` on supported models; these can change behavior. Legacy `--effort none` keeps the provider default.
- **Replay:** Use a new folder for changed settings. `--verify` always replays the full log, including older protocols. [Offline speed test](benchmarks/runner.py).

## Findings

Historical results (before the protocol 3 budget and response-format changes): **33 verified portfolios (`544` contracts, `913.9M` tokens, `0` truncations)** at provider-native defaults:

![SwarmClash Failure Modes Taxonomy](paper/figures/fig2_failure_taxonomy.png)

![SwarmClash Single-Episode Trajectory](paper/figures/fig3_case_study.png)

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
