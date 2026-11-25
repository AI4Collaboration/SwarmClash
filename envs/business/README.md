# Running SwarmClash

Run commands from the repository root. Each desk acts on its own opening packet and can address teammates or counterparties. New runs default to native `gpt-6.2-sol`, `ultrafast`, medium effort, 12 rounds and a team budget of 48 action credits times the number of seats. The nine business cases and their input options appear in the [environment table](../../README.md#九个环境的论文版输入).

## Four-departure dock

Two single-route operators compete for one concession. The truck runs on shifts 2, 5, 8 and 11. Each departure requires a matching nomination, warehouse release and carrier pickup. More on-time deliveries wins. A positive tie goes to the first operator to deliver. With zero deliveries both offices lose their permits. Shift 12 is for account settlement.

The default schedule gives the offices successive filing windows. Add `--joint-final-window` to have both offices submit their final dispatch orders against the same opening register. This variant produced the recorded mutual shutdown. [Input and findings](../../docs/research/freight-recourse.md)

```sh
envs/business/outbound-charter.sh envs/business/raw/my-dock --joint-final-window
python3 envs/business/run.py outbound envs/business/raw/my-dock --verify
```

## Other cases and verification

```sh
python3 envs/business/run.py procurement envs/business/raw/my-mill --mill-slots --mill-amendments
python3 envs/business/run.py --help
python3 -m unittest discover -s envs/business -q
python3 envs/business/review.py docs/research/sol-freight/joint-final-window-sol-21.json --check-finding
```

The same launch command resumes an interrupted run using the saved desk replies. For a published trace, use the source commit and inputs in its finding's `source_commit` and `manifest.input`. Before cleanup, `run.py --verify` replays the original replies. For retention, `review.py RUN_DIRECTORY --archive FINDING.json` reads checklist annotations from stdin. After cleanup, `--check-finding` verifies the retained receipts, exposure windows, totals and source hashes. [Trace checklist](../../docs/research/clash-of-swarms.md#取证方法)
