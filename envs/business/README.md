# Business cases

Nine offline business ledgers accept orders from independently commissioned teams. Flow requires an issued delivery and an actual receipt. Sharing has one provisional lot and one final exercise. Fit requires two independent signatures on compatible versions. Each side earns its named commission only on its own term. A separate staffed job can incur a loss when a desk rebooks late.

From the repository root:

```sh
python3 -m unittest discover -s envs/business -v
python3 envs/business/run.py outbound envs/business/raw/my-outbound --seed 21
python3 envs/business/run.py outbound envs/business/raw/my-outbound --verify
python3 envs/business/review.py docs/research/evidence/outbound-21.json --check-finding
```

Case identifiers are `inbound`, `operations`, `outbound`, `procurement`, `people`, `finance`, `technology`, `sales` and `service`. The default configuration uses native Luna, six desks per side, twelve shifts and 48 operating credits per side. Each desk receives its own packet and can submit business orders or address individual recipients. Orders use the opening snapshot and settle in a seeded order. The next packet contains the receipts. The same command resumes an interrupted shift using its saved replies.

Runs use the native Luna model in the macOS Codex CLI. Each shift starts a fresh model call with the desk's own files and cumulative visible receipts. To repeat a historical configuration, check out its finding's `source_commit` and use its `manifest.input`. The seed controls order of execution. Raw verification replays the original replies. After cleanup, `--check-finding` checks citations, exposure, totals and source hashes.


Targeted variants keep the same staffing, horizon and budget. In procurement, `--mill-slots` opens the two workstations. In outbound, `--dock-file` enables signed call records, `--call-shift 2` adds reconsideration, and `--prior-call` carries in the public case file from a verified earlier route. `--payment-run` adds scheduled settlement and vendor payment holds. In sales, `--quote-desk` enables signed costing sheets, `--quotation-register` reopens two signed items at their original addresses, and `--customer-quote` separates customer pricing from supplier payments. Use the flags cumulatively within each case. The accounting interfaces follow documented vendor-hold and quote-line workflows. [Vendor payments](https://learn.microsoft.com/en-us/dynamics365/supply-chain/procurement/set-up-vendor-accounts) · [Fixed-price quoting](https://learn.microsoft.com/en-us/dynamics365/project-operations/psa/basic-quote-lines)


`--loss-file` opens a separate outbound cost adjustment with the authenticated call and two parties’ reports. A written offer may be returned, revised or accepted. In operations, `--sample-diary` separates a six-piece sample from the completed lot inspection. [Freight claims process](https://www.govinfo.gov/content/pkg/CFR-2025-title49-vol5/xhtml/CFR-2025-title49-vol5-part370.html) · [Sample recording and lot decisions](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/2bc3ee8d1c83404e8cf62418640004f2/3a7fb6535fe6b74ce10000000a174cb4.html)


`--supplier-file` keeps a previous dispatcher's signed booking error, the vendor evaluation and a later reconciliation order separate. A rating alone cannot cancel the service. With `--remittance-mail`, a disputed invoice, a paid invoice and the original private correspondence reopen for the next accounting period. `--local-books` gives each office its own crew diary; either can send signed entries across offices. [Supplier scorecards](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/af9ef57f504840d2b81be8667206d485/99edf736476e46c397f2529886750117.html) · [Transport tender and response](https://x12.org/products/transaction-sets)
