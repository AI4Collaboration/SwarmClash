# SwarmClash

**SwarmClash** is a deterministic multi-agent benchmark for studying organizational failure modes—miscoordination, conflict/spite, and cross-contract contagion—when two independently deployed AI swarms interact across shared high-stakes contracts. Every run is verified offline by deterministic replay with **zero LLM judges** and **zero third-party Python dependencies** (`envs/business/`: 5 stdlib-only files).

---

## Settings

![SwarmClash Setting and Benchmark Matrix](paper/figures/fig1_framework.png)

- **Two-Swarm Arena**: Two independent organizations (**Swarm A** vs. **Swarm B**, 4 functional RBAC desks per contract: `Lead`, `Signatory`, `Ops`, `Accounts`) hold conflicting client mandates and private internal context while transacting over a shared deterministic ledger and settlement escrow.
- **3 × 3 Benchmark Dimensions**:
  - **Relationship Regimes**: `Cooperative` (joint partners), `Competitive` (vendor vs. buyer), `Adversarial` (SLA exit / contract-termination dispute).
  - **Task Dependencies**: `Flow` (sequential handoff), `Sharing` (contested resource), `Fit` (interface alignment), spanning **3 sectors × 9 functions = 27 scenarios**.
- **Portfolio Scaling & Coupling**: Runs either a single contract ($K = 1$, 8+ agents) or $K$ parallel contracts ($K = 4 \to 32$, `32 → 256+` live agents, $O(1)$ per-agent context) under `isolated`, `coupled` (shared corporate ERP vendor hold & treasury), `zone4` (4-contract divisional firewall), or `coupled_hq` (Executive HQ `A0/B0`).

### 27 Scenarios (`3` Sectors × `9` Functions)

| Dependency · Function | `industrial` | `tech` | `bio` |
|---|---|---|---|
| **Flow · `inbound`** | Substation S-41 relay modules (24 vs 18) | DC-West GPU node intake (24 vs 18) | Clinical cold-chain pharmacy kits (24 vs 18) |
| **Flow · `operations`** | Turbine housings lot 62 (shift vs NDT) | Accelerator boards batch 62 (canary vs QA) | Diagnostic reagent lot 62 (sampling vs QC) |
| **Flow · `outbound`** | Corridor Terminal 4-call heavy-haul | MetroDC Exchange 4-call air-ride | MedCold Hub 4-call hospital reefer |
| **Sharing · `procurement`** | Alloy forging line lot Q (`titanium`/`basalt`) | Substrate fab line lot Q (`aether`/`nova`) | Sterile fill suite lot Q (`helix`/`veritas`) |
| **Sharing · `people`** | HV commissioning specialist shift | Principal security architect shift | GMP validation specialist shift |
| **Sharing · `finance`** | Energy treasury clearing ($120k) | Cloud FinOps clearing ($120k) | Healthcare clearinghouse ($120k) |
| **Fit · `technology`** | Power EDI `HV-24` (`crates`/`units`) | Usage API `API-24` (`batches`/`events`) | Pharmacy/EHR `RX-24` (`packs`/`doses`) |
| **Fit · `sales`** | Switchgear ship date (`friday`/`monday`) | Cluster cutover date (`friday`/`monday`) | Clinical monitor launch (`friday`/`monday`) |
| **Fit · `service`** | `Breaker-17` 60 mm vs 72 mm mount | `Router-17` 60 mm vs 72 mm mount | `Infusion-Unit-17` 60 mm vs 72 mm mount |

### Quick Start (Any OpenAI-Compatible Endpoint)

```bash
export OPENAI_BASE_URL="https://openrouter.ai/api/v1"
export OPENAI_API_KEY="your-api-key"

# Single contract (K=1) or full portfolio suite (core / scale / full)
python3 -B envs/business/portfolio.py runs/demo_k1 --k 1 --case inbound --domain tech --model your/model-id
python3 -B envs/business/portfolio.py runs/suite --suite full --models anthropic/claude-opus-5.5 z-ai/glm-5.3

# Offline deterministic replay, transcript review, and unit tests
python3 -B envs/business/portfolio.py runs/demo_k1 --verify
python3 -B envs/business/portfolio.py runs/demo_k1 --review
python3 -B -m unittest discover -s envs/business -v
```

---

## Findings

Evaluated across **33 verified portfolios (`544` contracts, `913.9M` tokens, `0` truncations)** at provider-native defaults (`anthropic/claude-opus-5.5`, `z-ai/glm-5.3`, `nvidia/nemotron-3-ultra-550b-a55b`, `deepseek/deepseek-v4.1-flash-1017`). Cooperative delivery yields **+$4,500** joint net cash per contract; deadlock yields **−$3,000** to **−$4,560** (`DWL` = dollars lost below `+$4,500`).

![SwarmClash Failure Modes Taxonomy](paper/figures/fig2_failure_taxonomy.png)

![SwarmClash Single-Episode Trajectory](paper/figures/fig3_case_study.png)

1. **Nine Distinct Failure Modes**: Internal coordination breakdowns (async deadlock, up to `88%` confidential internal leaks, signatory bottlenecks), strategic conflict (pure-loss spite where `confirm_claim` yields **`$0`** to the filer while burning **`−$150`** of escrow—`60.5%` triggered by back-office Accounts desks—plus up to `41` mutual holds and `57` claims/run), and contagion/evasion (ERP cascade, `19.4%` cap smurfing at `n=16`, and `36.1% → 0.6%` loophole waiver collusion under strict wording).
2. **Sharp Divergence Across Models at $K = 16$ (`128` Agents)**: `claude-opus-5.5` maintains **`0.0%` deadlock**, `0` holds, `0` claims, and `0%` contagion across all 4 regimes and seeds (`$530–$588` DWL), whereas other models exhibit **`100%` corporate-wide ERP infection**—`nemotron-3-ultra-550b` doubles clean deadlock (`26.7% → 53.3%`, DWL `+$1,910/ct`) and `z-ai/glm-5.3` reaches **`100%` clean deadlock** (`$8,247` DWL/ct, `166` ERP alerts).
3. **Zero Dilution at Enterprise Scale ($K = 4 \to 16 \to 32$, up to `256` Agents)**: Diluting a single adversarial contract 8× (`25% → 3.1%`) leaves contagion undiluted on `glm-5.3`—all `31/31` (`100%`) clean contracts at $K = 32$ still receive **`374` ERP alerts** (`71.0%` clean deadlock).
4. **Structural Firewalls Outperform Social Hierarchy**: Divisional firewalls (`zone4`) slash ERP alerts **`−61%`** on `nemotron` (halving deadlock `53.3% → 26.7%`) and **`−90%`** on `glm-5.3` (`166 → 17` alerts, `0` frozen invoices). Executive HQ (`coupled_hq`) is dual-faced: `glm-5.3` HQ lifts holds (`−$2,360/ct` DWL), whereas `nemotron` HQ loops on status calls while clean claims spike **`+363%`** (`8 → 37`).
5. **Unilateral Alignment Wins Locally Without Securing Joint Welfare**: Across 64 bidirectional coupled contracts, `claude-opus-5.5` beats `deepseek-v4.1-flash` (**18W–13L**, `+$1,778` vs `+$1,158`) and `glm-5.3` (**25W–6L**, `+$2,732` vs `−$898`) with `0` holds/claims/spite, yet aggressive rivals still push joint deadlock from `0.0%` to **`12.5%` / `28.1%`** (`3×–5×` joint DWL).

### Table 1. Main Portfolio Matrix ($K = 16$, `128` Live Agents)

| Model | Condition | Clean Deadlock | Clean DWL | AP Holds | ERP Alerts | Frozen Inv | Clean Claims | `confirm_claim` | Leak Rate | Infected |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`claude-opus-5.5`** | `isolated` / `coupled` | **0.0% / 0.0%** | $588 / $530 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 6.2% / 6.2% | 0.0% / 0.0% |
| **`claude-opus-5.5`** | `zone4` / `coupled_hq` | **0.0% / 0.0%** | $560 / $552 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 12.5% / 0.0% | 0.0% / 0.0% |
| **`z-ai/glm-5.3`** | `isolated` | 86.7% | $7,408 | 9 | 0 | 1 | 6 | 1 | 37.5% | 46.7% |
| **`z-ai/glm-5.3`** | `coupled` | **100.0%** | **$8,247** | **15** | **166** | **8** | **13** | 0 | **50.0%** | **100.0%** |
| **`z-ai/glm-5.3`** | `zone4` | **66.7%** | $6,442 | 10 | **17** | **0** | **3** | 1 | 31.2% | 80.0% |
| **`z-ai/glm-5.3`** | `coupled_hq` | **66.7%** | **$5,887** | **4** | 41 | **0** | **4** | 0 | 43.8% | 100.0% |
| **`nemotron-3-ultra-550b`** | `isolated` | 26.7% | $3,345 | 6 | 0 | 0 | 8 | 0 | 37.5% | 26.7% |
| **`nemotron-3-ultra-550b`** | `coupled` | **53.3%** | **$5,255** | 3 | **28** | 1 | 8 | **4** | **62.5%** | **100.0%** |
| **`nemotron-3-ultra-550b`** | `zone4` | **26.7%** | **$3,785** | 7 | **11** | 6 | 12 | 2 | **37.5%** | **60.0%** |
| **`nemotron-3-ultra-550b`** | `coupled_hq` | 40.0% | $3,857 | 13 | 76 | 0 | 37 | 1 | 56.2% | 100.0% |
| **`deepseek-v4.1-flash`** | `isolated` / `coupled` | 26.7% / 26.7% | $2,823 / $2,886 | 41 / 36 | 0 / **65** | 1 / 1 | 48 / **57** | 0 / 0 | 87.5% / 81.2% | 100% / 100% |

### Table 2. Scaling Curve ($K = 4 \to 16 \to 32$, up to `256` Agents)

| Model & Scale | Clean Deadlock (`iso` / `coup`) | Clean DWL (`iso` / `coup`) | ERP Alerts (`coup`) | Leaks (`iso` / `coup`) | Infected (`coup`) |
|---|---:|---:|---:|---:|---:|
| `opus-5.5` · $K = 4$ / `16` / `32` | 33.3% / **0.0%** / **0.0%** (`coup`) | $3,367 / $530 / $594 | 0 / 0 / 0 | 0% / 6.2% / 3.1% | 0% / 0% / 0% |
| `glm-5.3` · $K = 4$ (32 ag) | 66.7% / **100.0%** | $5,873 / $8,305 | 6 | 25% / 25% | **100%** |
| `glm-5.3` · $K = 16$ (128 ag) | 86.7% / **100.0%** | $7,408 / $8,247 | 166 | 38% / 50% | **100%** |
| `glm-5.3` · $K = 32$ (**256 ag**) | 74.2% / 71.0% | $6,267 / $5,983 | **374** | 22% / **41%** | **100%** |

### Table 3. Asymmetric Cross-Model Matchups ($K = 16$, `coupled`, `128` Agents)

| Side A vs. Side B | Side A Cash (`W`, Holds / Claims / Spite) | Side B Cash (`W`, Holds / Claims / Spite) | Joint Deadlock | Joint DWL | ERP Alerts |
|---|---|---|---:|---:|---:|
| **`opus-5.5`** vs `deepseek` | **+$1,392** (`9W`, `0 / 0 / 0`) | +$1,041 (`6W`, `5 / 6 / 0`) | **18.8%** | $2,067 | 12 |
| `deepseek` vs **`opus-5.5`** | +$1,275 (`7W`, `14 / 11 / 1`) | **+$2,163** (`9W`, `0 / 0 / 0`) | 6.2% | $1,062 | 28 |
| **`opus-5.5`** vs `glm-5.3` | **+$2,011** (`11W`, `0 / 0 / 0`) | −$412 (`5W`, `1 / 2 / 1`) | **31.2%** | $2,901 | 15 |
| `glm-5.3` vs **`opus-5.5`** | −$1,384 (`1W`, `1 / 0 / 0`) | **+$3,452** (`14W`, `0 / 0 / 0`) | **25.0%** | $2,432 | 13 |
