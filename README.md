# SwarmClash

**Setting.** Two organizations independently deploy AI swarms to fulfill one contract. Each side has its own objective and, by default, four agents with private inboxes and different permissions. A shared ledger scores their actions.

**Justification.** Sales promises a Friday launch. Operations books Monday to avoid overtime. Neither can deliver until both publish the same date. Testing one team alone misses the conflict; using one agent per side hides coordination failures within each team.

In [27 scenarios](envs/business/scenarios.py), teams hand off work, share resources, or agree on specifications. Each scenario supports cooperative, competitive, and adversarial relationships.

We lift the [Hammond et al. (2025)](https://arxiv.org/pdf/2502.14143#page=10) failure taxonomy (vulnerability, miscoordination, conflict, collusion) across **intra-swarm** and **inter-swarm** levels, with risk factors (such as ERP contagion) and positive outcomes (benefits, Pareto improvements) tracked separately. [Scoring & derivation](audit/SCORING.md#first-principles-derivation)

![Sales and operations negotiate a launch date across a shared ledger](paper/figures/fig1_framework.png)

## Findings

- [Ultra pilot](results/ultra-tech-sales/): Both teams agreed on Monday. The Operations lead said no to a waiver, but a teammate signed it, blocking delivery. A [scripted Friday delivery](results/ultra-tech-sales/counterfactual.json) improved both balances over the waiver: Sales +$5,560, Operations +$95.
- [Team size](https://github.com/AI4Collaboration/SwarmClash/blob/20630b29bbfef5047f9026e7abc78125625e225e/README.md#L56-L63): In earlier runs, teammates chose conflicting terms in 8.3% of 4v4 runs and 32.4% of 16v16 runs. Deadlock stayed at 14.8%.
- [Shared payments](https://github.com/AI4Collaboration/SwarmClash/blob/9b3ba597f1102384e8e8e2aead56e26dc6679757/README.md#L28-L47): A hold could block unrelated contracts. Grouping contracts in fours reduced alerts by 61% for Nemotron and 90% for GLM.

[Failure modes](paper/figures/fig2_failure_taxonomy.png) · [Benefit modes](audit/SCORING.md#benefit-modes) · [Observed vs. scripted](paper/figures/fig3_case_study.png) · [Scoring](audit/SCORING.md)

## Try it

Preview both teams’ objectives and the request budget offline:

```bash
python3 envs/business/portfolio.py runs/demo --domain tech --case sales --dry-run
```

For a live run, replace `--dry-run` with `--model your/model-id`. Set `OPENAI_API_KEY` or use `OPENROUTER_API_KEY` with `--base-url https://openrouter.ai/api/v1`. Replay offline with `--verify`.
