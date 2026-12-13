# SwarmClash

What happens when agents and swarms deployed by different groups interact?

## Settings

Two teams of four agents negotiate a shared contract. For example, sales promises a Friday launch, but operations has capacity on Monday. A Python ledger records whether they deliver, agree to a waiver, or deadlock.

![Two swarms across 27 scenarios and three relationships: cooperative, competitive and adversarial](paper/figures/fig1_framework.png)

Preview the example without API calls:

```bash
python3 envs/business/portfolio.py runs/demo --domain tech --case sales --dry-run
```

Replace `--dry-run` with `--model your/model-id` to run. Use `OPENAI_API_KEY` for OpenAI or `OPENROUTER_API_KEY` with `--base-url https://openrouter.ai/api/v1` for OpenRouter. Use `--verify` for offline replay.

## Findings

In [earlier trials](https://github.com/AI4Collaboration/SwarmClash/blob/9b3ba597f1102384e8e8e2aead56e26dc6679757/README.md#L28-L47), a payment hold on one contract could block unrelated work. Limiting holds to groups of four contracts reduced alerts by 61% for Nemotron and 90% for GLM.

[Failure modes](paper/figures/fig2_failure_taxonomy.png) · [Illustrative example](paper/figures/fig3_case_study.png)
