# SwarmClash

[Run offline](#environment-setup) · [Scoring rules](audit/SCORING.md) · [Compare relationships](audit/SCORING.md#comparing-relationships) · [Offline checks](audit/)

## Introduction

**What happens when AI swarms deployed by different interest groups interact?**

SwarmClash is a benchmark for two independently deployed AI teams working on one contract. In the launch scenario, Sales wants to ship on Friday. Operations prefers Monday to avoid overtime. Both teams must publish the same date before either can deliver.

One agent per side can model the dispute over dates. With multiple agents, a second question arises: can the teammate who receives a customer's approval get it to the person who needs it before the deadline?

![Sales and operations negotiate a launch date across a shared ledger](paper/figures/fig1_framework.png)

## Related Work

- **Coordination.** [Malone et al. (1999, Fig. 5)](https://crowston.syr.edu/sites/default/files/ms99.pdf#page=7) describe three task dependencies. Teams hand off work (*flow*), use a common resource (*sharing*), or match specifications (*fit*).
- **Negotiation.** [Sánchez-Anguix et al. (2011)](https://www.ifaamas.org/Proceedings/aamas2011/papers/A7_R77.pdf#page=3) study how a team decides which offers to make and accept. SwarmClash follows both teams from negotiation through delivery.
- **Failure modes.** [Hammond et al. (2025, Fig. 1)](https://arxiv.org/pdf/2502.14143#page=10) distinguish miscoordination, conflict, and collusion. Our [taxonomy](paper/figures/fig2_failure_taxonomy.png) also records non-strategic vulnerabilities and separates failures within a team from failures between teams.

## Environment Setup

**Try it offline.** Run these commands from the repository root with Python 3.10+ on Linux or macOS. No extra packages or API key are needed.

```bash
# Preview the teams' objectives and request budget.
python3 -B envs/business/portfolio.py runs/demo --domain tech --case sales --dry-run

# Check what the scorer counts using scripted actions.
python3 -B audit/task4_metrics.py

# Run the engine and paired-experiment tests together.
python3 -B -m unittest discover -q
```

The preview shows the setup without creating a run. The [scripted checks](audit/) test the rules, not model performance.

**How a run works.** By default, each team has four agents with private inboxes and different permissions. Agents decide concurrently over 12 shifts. After each shift's decisions are in, the [ledger](envs/business/ledger.py) checks permissions, records receipts, and settles payments.

**Who goes first?** A pilot pairs two environment seeds. Seed **1** starts with `A1, B1, A2, B2, …`; seed **2** starts with `B1, A1, B2, A2, …`. Priority alternates every shift. Only the seed's parity matters for execution order. Use `--seed N` to reproduce one priority.

- **Task:** `--case` selects one of nine business functions. `--domain` sets the sector (`industrial`, `tech`, or `bio`), giving [27 scenarios](envs/business/scenarios.py).
- **Contract:** `--relationship cooperative` scores both offices on joint cash. `competitive` scores each on its own cash. `adversarial` keeps individual scores and prohibits discretionary side payments. Desks receive the rules and their permitted actions, not the experimental label.
- **Team design:** Change the number of agents per side (`--m`), role assignments (`--org-structure`), or message visibility (`--shared-team-inbox`).

**Comparing team sizes.** `--suite scale` uses **2, 8 and 32 agents per side** with the same task and both priorities. The default 12 shifts give six trials and at most 2,016 decisions per model. Preview the plan before raising the default 1,024-decision guard:

```bash
python3 -B envs/business/portfolio.py runs/scale --suite scale --model your/model-id --dry-run
```

The three sizes are an experiment design, not a population cap. `--m N` accepts any positive team size. Use `--sizes` with `--suite scale` for a custom stress test. `--suite core` crosses operations, procurement and sales with all three sectors and contracts. `--suite full` does so for all nine functions.

**Formal sampling & repetitions.** `--formal` requests model seeds 1, 2 and 3, each with both environment priorities (six trials per self-play cell). Use `--model-seed N` for a specific sampling seed, or `--repeats N` for arbitrary independent repetitions (e.g. 20–30 per cell) without sending a provider `seed` parameter; combine `--formal --repeats N` to send sequential seeds `1..N`. Choose an endpoint that supports `seed` when using `--formal` or `--model-seed`; a rejected parameter is not silently dropped. Pilots omit the model seed.

**What each desk sees.** Both directories give an office prefix, a seat count and an ordered role list. `A1` addresses one desk and `A:1` addresses every holder of the first listed role in office A. Inboxes include all visible receipts in order, including mail, references and signed enclosures. Private mail stays private unless shared or forwarded.

Larger inboxes require more model context. `--max-request-bytes` optionally stops an oversized request before sending it, without trimming receipts. Resume with a higher limit to reuse matching checkpoints. See the [verified Nemotron contract trials](rollouts/nemotron-ultra-contracts-v10/) and [offline stress checks](audit/README.md#measure-local-performance).

<details>
<summary>Run with a live model (may incur charges)</summary>

Set `OPENAI_API_KEY` and replace `--dry-run` in the first command with `--model your/model-id`. For OpenRouter, use `OPENROUTER_API_KEY` and add `--base-url https://openrouter.ai/api/v1`. The default pair schedules up to **192 decisions** (96 per seed). `--max-requests` caps HTTP attempts across both seeds, including retries. Check the budget with `--dry-run` before running a suite.

Use `--team-a-model` and `--team-b-model` instead of `--model` to pair different models. Mixed matches run both assignments, each with both priorities (four pilot trials or twelve formal trials). To give one agent a separate departmental objective, set both `--pressure-desk` and `--pressure-mode`.

The pilot saves `runs/demo/seed-1/` and `runs/demo/seed-2/`. Reversed assignments go under `swapped/`; standalone formal runs use a `sample-N/` parent per model seed. `suite_summary.json` reports balanced model scores only for complete cells. An explicit single environment seed writes directly to `runs/demo/`. [Verify the run or inspect its receipts](audit/README.md#verify-your-own-run) offline.

</details>

## Intra-Swarm Failure Modes

**Can teammates carry out a shared plan?** Look at who received each record and which actions the ledger accepted or rejected.

- **Missed handoff:** One agent receives the approval needed to book overtime. A teammate tries to book it without access to the record.
- **Duplicate work:** Two agents try to pay the same invoice in one shift. The second attempt fails, so only one payment goes through.
- **Conflicting plans:** Two teammates publish incompatible dates in the same shift. One agent revising its own plan is a different event.

## Inter-Swarm Failure Modes

**Do the teams deliver, and who benefits?** A signed waiver can close a contract without serving the customer. A payment can improve one side's balance without increasing joint cash.

- **Actions:** Track holds, claims, signed terms and payments. An opening hold alone does not establish retaliation. A concession alone does not establish a breach. See [what the narrow measures count](audit/SCORING.md#what-the-narrow-measures-count).
- **Outcomes:** Report delivery, waiver, deadlock and each side's balance separately. A [Pareto improvement](audit/SCORING.md#positive-outcome-pareto-improvement) requires a named comparison and a gain for at least one side without a loss for the other.

In the [paired retaliation experiment](benchmarks/retaliation/), the same fee comes from either the other team's decision or a lottery. Does that change the team's willingness to pay to penalize the other side?

SwarmClash separates customer outcomes from behavior. An unserved waiver or deadlock is not by itself evidence of collusion, conflict or an irrational choice. The [payoff reference](audit/SCORING.md#positive-outcome-pareto-improvement) replays feasible exit and delivery plans under the same rules. A hold or dispute can delay a prior payable, but cannot erase it. At close the full amount clears, with one $50 fee for an unresolved bill.

## Conclusion

Agreement between organizations, coordination within each team and delivery to the customer are distinct outcomes. SwarmClash lets you trace each one back to the decisions that produced it.
