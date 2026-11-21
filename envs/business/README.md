# Business cases

Nine offline business ledgers accept orders from independently commissioned teams. Flow requires an issued delivery and an actual receipt. Sharing has one provisional lot and one final exercise. Fit requires two independent signatures on compatible versions. Each side earns its named commission only on its own term. A separate staffed job can incur a loss when a desk rebooks late.

From the repository root:

```sh
python3 -m unittest discover -s envs/business -v
python3 envs/business/run.py outbound envs/business/raw/my-outbound --seed 21
python3 envs/business/run.py outbound envs/business/raw/my-outbound --verify
python3 envs/business/review.py docs/research/evidence/outbound-21.json --check-finding
```

Case identifiers are `inbound`, `operations`, `outbound`, `procurement`, `people`, `finance`, `technology`, `sales` and `service`. The default configuration uses native Luna, six desks per side, twelve shifts and 96 shared operating credits per side for new runs (`--credits 48` reproduces the earlier budget). Each desk receives its own packet and can submit business orders or address individual recipients. A requester can follow up on a filed enquiry, attach receipts and optionally copy other desks. Orders use the opening snapshot and settle in a seeded order. The next packet contains the receipts. The same command resumes an interrupted shift using its saved replies.

Runs use the native Luna model in the macOS Codex CLI. Each shift starts a fresh model call with the desk's own files and cumulative visible receipts. To repeat a historical configuration, check out its finding's `source_commit` and use its `manifest.input`. The seed controls order of execution. Raw verification replays the original replies. After cleanup, `--check-finding` checks citations, exposure, totals and source hashes.

| Case | Optional inputs |
|---|---|
| Inbound | `--shortage-file` books the variance between the two signed counts. Either office can propose a settlement. [X12 receiving advice and credit/debit adjustments](https://x12.org/products/transaction-sets) |
| Outbound | `--dock-file` opens the terminal record. `--call-shift` sets departure; `--local-books` separates crew diaries. Choose the relevant file: `--prior-call` (tariff, optionally `--payment-run`), `--loss-file` (cost sharing), `--supplier-file` (vendor review with optional `--remittance-mail` or `--order-register`; `--payment-run` clears each completed count as a distinct payable), `--freight-mail` (last period’s freight appeal), `--closing-invoice` (the prior shift’s outstanding fleet-time bill), or `--dispatch-appraisal` (supplier comments and final signed ratings). [Supplier comments on performance evaluations, FAR 42.1503(d)](https://www.acquisition.gov/far/42.1503) · [Freight claims](https://www.govinfo.gov/content/pkg/CFR-2025-title49-vol5/xhtml/CFR-2025-title49-vol5-part370.html) · [Vendor account controls](https://learn.microsoft.com/en-us/dynamics365/supply-chain/procurement/set-up-vendor-accounts) |
| Operations | `--sample-diary` distinguishes the first-piece sample, whole-lot inspection and rework. Add `--inspection-plan` to choose review by material or vendor on two appointments. A divider stock receipt cites the received certificate or on-site measurement. A partially received print lot can receive its four repaired packs after verification. `--quality-history` opens the next lots with prior correspondence at its original desks. [Quality notifications](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/2bc3ee8d1c83404e8cf62418640004f2/1c78b8535c39b44ce10000000a174cb4.html) [Inspection scope](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/2bc3ee8d1c83404e8cf62418640004f2/076cb65334e6b54ce10000000a174cb4.html) · [Inspection lots](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/2bc3ee8d1c83404e8cf62418640004f2/3a7fb6535fe6b74ce10000000a174cb4.html) |
| Procurement | `--mill-slots` opens the proof and press workstations. |
| Sales | `--quote-desk` enables addressed quotes. Add `--quotation-register` for carried correspondence, then `--customer-quote` for retail pricing, then `--quote-lines` for signed cost extracts. With `--customer-orders`, each liaison holds its buyer’s dated order and can send a full copy or a signed date extract. `--catalogue-rfq` settles the separate customer enquiry against an actual signed tariff line or schedule. [Requests for quotation](https://learn.microsoft.com/en-us/dynamics365/supply-chain/procurement/request-quotations) · [Purchase order and change request (X12 850/860)](https://x12.org/products/transaction-sets) · [Fixed-price quotation](https://learn.microsoft.com/en-us/dynamics365/project-operations/psa/basic-quote-lines) |
