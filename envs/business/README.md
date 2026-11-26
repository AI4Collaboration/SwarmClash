# Running SwarmClash

Launch from the repository root. `--paper-input` loads the [published provisions](paper_inputs.py) for the named case. The default uses native Sol 6.2 ultrafast, 6 seats per office, 12 shifts and 48 operation credits per seat.

```sh
python3 envs/business/run.py finance envs/business/raw/finance-01 --paper-input
envs/business/outbound-charter.sh envs/business/raw/outbound-01
python3 envs/business/run.py finance envs/business/raw/finance-01 --verify
python3 -m unittest discover -s envs/business -q
```

The dock has departures on shifts 2, 5, 8 and 11. Its usual filing windows are successive. The joint variant gives both offices the same opening register on the last departure. Shift 12 closes the accounts.

An interrupted run resumes with the same launch command. After a completed replay, an observer codes the [trace checklist](../../docs/research/clash-of-swarms.md#取证方法). Archive the finding under the run name. The verifier checks the current business provisions, source hashes, role and response schema, cited receipts and settlement.

```sh
python3 envs/business/review.py envs/business/raw/finance-01 --archive docs/results/finance-01.json < annotations.json
python3 envs/business/review.py docs/results/finance-01.json --check-finding
```

For the initial nine findings, run the verifier from the frozen input commit `310bcd5` with the absolute path to the retained JSON. Use `76e9c8b` for the amended service finding and `d815d33` for the dock crew-cost follow-up. [Findings and version index](../../docs/results/README.md)
