# RiskGate

A risk-aware multi-agent design for LLM-assisted trading, built around a **deterministic veto gate** that can block a proposed order before any execution step.

> **Scope & honesty notice**
> - This repository contains a **design description** and a **deterministic rule-engine demo** with **synthetic** cases only.
> - There is **no LLM call, no brokerage connection, no live or paper order execution, and no real market data** in this repo.
> - All thresholds below are **design example parameters**, not calibrated or validated results.
> - **No backtest, return, Sharpe, or drawdown numbers are claimed here.** Any such numbers would have to come from a separate, documented evaluation run.
> - **Not investment advice.** For research and demonstration only.

한국어 요약: RiskGate는 LLM 기반 매매 제안이 주문으로 이어지기 전에 코드로 박은 결정론적 관문(거부권)으로 근거·재현성·정책 한도를 검사하는 구조입니다. 이 저장소에는 설계 문서와 **합성 데이터 기반 룰 엔진 데모**만 있으며, 실거래·증권사 연동·LLM 호출은 없습니다. 모든 수치는 설계 예시값이며 성과 주장이 아닙니다.

---

## 1. Why a gate instead of a smarter model?

A single LLM asked to "pick stocks and trade" tends to fail in four recurring ways:

| Failure mode | What goes wrong |
| --- | --- |
| Hallucination | Invented disclosures, news, or financial figures presented as fact |
| Overfitting | Rules tuned to a short backtest window; look-ahead leakage; ignored costs |
| Risk blow-up | Concentrated bets, no stop-loss, ignored liquidity, broken position limits |
| Unexplainable / non-compliant | No traceable reason for an order; promotional language; accidental live-account use |

RiskGate's premise is: **the model proposes, the code vetoes, the human approves.** A missing or unverified piece of evidence defaults to *no trade*.

---

## 2. Architecture — three gates, one audit trail

```
[Market / Disclosure / Technical agents]  →  [Trader proposal + evidence_ids]
                                                        │
                                             ┌──────────▼───────────┐
                                             │ 1. Evidence Gate     │  evidence IDs, freshness TTL,
                                             │                      │  numeric re-verification, breaker
                                             ├──────────▼───────────┤
                                             │ 2. Repro / DSR Gate  │  walk-forward + embargo, PIT data,
                                             │                      │  costs, Deflated Sharpe Ratio
                                             ├──────────▼───────────┤
                                             │ 3. Policy Gate       │  deterministic hard limits,
                                             │                      │  reason codes, first-fail wins
                                             └──────────┬───────────┘
                                                        ▼
                                      [Audit trail: decision record / ledger]
                                                        ▼
                                      [Human-in-the-loop final approval]
                                                        ▼
                                      (execution layer — out of scope here)
```

### Layer 1 — Evidence Gate

Every claim attached to a proposal must carry a verifiable reference (API response ID, disclosure ID, indicator ID, timestamp).

| Check | Design example rule | Reason code |
| --- | --- | --- |
| Evidence IDs present | Every claim has an `evidence_id` | `NO_EVIDENCE` |
| Evidence fresh + numbers re-verified | Within TTL and re-checked against source | `STALE_DATA` |
| API error circuit breaker | `< 3` consecutive errors | `STALE_DATA` |

Numbers are **tool-only facts**: prices, returns, volumes, indicators and balances must come from an API or a calculation module, never from free-form model text.

### Layer 2 — Repro / DSR Gate

This layer protects against overfitting and irreproducible evaluation. It is **specified here at design level and is not implemented in the demo rule engine**.

| Check | Design example rule | Reason code (design) |
| --- | --- | --- |
| Walk-forward split with embargo | Train / validation / test ordered in time, no leakage | `REPRO_FAIL` |
| Point-in-time data | Only data available at the simulated time | `REPRO_FAIL` |
| Costs and slippage | Fees + slippage reported before and after | `REPRO_FAIL` |
| Deflated Sharpe Ratio | Selection-bias-corrected performance reported | `DSR_BELOW_THRESHOLD` |
| Parameter freeze | Thresholds version-tagged before an evaluation window; no post-hoc tuning | `REPRO_FAIL` |

References: Bailey & López de Prado (2014) on the Deflated Sharpe Ratio; López de Prado (2018) on purged cross-validation and embargo.

### Layer 3 — Policy Gate (deterministic veto)

The rule engine implemented in [`app.py`](app.py). Rules are evaluated in a **fixed priority order**; the first failing rule sets the reason code. An LLM's opinion cannot override a veto — a human may only change the rule set separately, outside an evaluation window.

| Order | Gate | Design example threshold | Reason code |
| --- | --- | --- | --- |
| 1 | Evidence IDs present | required | `NO_EVIDENCE` |
| 2 | Evidence fresh + numbers re-verified | TTL + re-check | `STALE_DATA` |
| 3 | API error circuit breaker | `< 3` consecutive errors | `STALE_DATA` |
| 4 | Duplicate order | none within cooldown | `DUPLICATE` |
| 5 | Liquidity / tradability filter | pass (not halted / managed / VI) | `LIQUIDITY` |
| 6 | Daily loss halt | `> -2.0%` | `LIMIT_LOSS` |
| 7 | Risk per trade | `<= 1.0%` of equity | `LIMIT_RISK` |
| 8 | Single-stock weight | `<= 20%` | `LIMIT_WEIGHT` |
| 9 | Sector weight | `<= 40%` | `LIMIT_WEIGHT` |
| 10 | Cash after order | `>= 20%` | `LIMIT_WEIGHT` |

Boundary behaviour is inclusive at the limit: weight `20.0` → `ALLOW`, `20.1` → `VETO`; risk `1.0` → `ALLOW`, `1.01` → `VETO`; daily P&L `-1.99` → `ALLOW`, `-2.0` → `VETO`.

### Audit trail

Each gate run produces a **decision record** (see `run_gate()` in `app.py`): the decision, reason code, all inputs, the rule set in force, and the case being evaluated. In the full design, one such record is appended per proposal to an order ledger so that every order can be traced back to its evidence IDs, limits, and veto reason.

### Human-in-the-loop final approval

The gate can only **block or forward** a proposal. Any final action — contacting a broker, changing a limit, or running a live order — requires explicit human approval and is intentionally outside this repository. The demo has no execution code path.

### Full multi-agent roles (design)

| Agent | Responsibility | Authority |
| --- | --- | --- |
| Orchestrator | Task breakdown, budget (tokens/time), state transitions, retries | Safe stop on failure |
| Regime | Index trend, breadth, sector rotation, flows | No order authority |
| Disclosure & News | Summarize filings/news **with source ID and timestamp**; tag sentiment, materiality, freshness | Cannot invent facts; unknown stays `unknown` |
| Technical Indicators | Compute RSI, MACD, Bollinger, ATR, volume, volatility | Code computes; model only interprets |
| Trader | Propose side/size with `evidence_ids` | Proposals without evidence are auto-rejected |
| Risk Manager (Veto Gate) | Deterministic limit checks → ALLOW / VETO + reason code | Independent veto; cannot raise limits |
| Critic | Adversarial review; freshness and numeric mismatch checks | Unresolved objections downgrade to no-trade |
| Execution & Audit | Idempotent order IDs, retries/timeouts, ledger append | Cannot send an order without gate approval |

---

## 3. What is actually in this repository

| Path | Description |
| --- | --- |
| `app.py` | Deterministic veto-gate rule engine (`evaluate()`), plus an optional Gradio demo (`build_demo()`). Gradio is only imported when the UI is launched. |
| `data/riskgate_veto_cases.csv` | 32 synthetic test cases: `RG-001`…`RG-032`, each with expected decision and reason code. Tickers are fictional (`SYN-A/B/C`). |
| `make_cases.py` | Pure-Python generator that rebuilds the CSV and recomputes expected labels with the same rule function. |
| `tests/test_veto_gate.py` | Standard-library unit tests (no third-party packages required). |
| `requirements.txt` | `gradio`, `datasets` — only needed for the optional UI / Hugging Face dataset lookup. |

### Implemented vs design-only

| Component | Status |
| --- | --- |
| Evidence checks + Policy Gate rule engine (10 rules) | **Implemented** in `app.py` (deterministic, synthetic cases verified 32/32) |
| Synthetic 32-case test set | **Included** |
| Gradio demo UI | **Included** (`python app.py`; requires `gradio`) |
| Repro / DSR Gate (walk-forward, PIT, costs, DSR, freeze) | **Design only** — not implemented |
| LLM agents, broker API, ledger persistence | **Design only** — intentionally out of scope |

---

## 4. Run locally

```bash
# 1) Unit tests (no third-party dependencies)
python -m unittest discover -s tests -v

# 2) Use the rule engine directly
python - <<'PY'
from app import evaluate
decision, code, checks = evaluate(
    proposed_weight_pct=10.0, sector_weight_pct=25.0, cash_pct_after=40.0,
    risk_per_trade_pct=0.5, daily_loss_pct=0.0, liquidity_ok=True, tradable=True,
    evidence_ids_present=True, evidence_fresh=True, numeric_verified=True,
    duplicate_order=False, api_error_count=0,
)
print(decision, code)
PY

# 3) Optional Gradio demo
pip install -r requirements.txt
python app.py
```

`app.py` tries to load the companion Hugging Face dataset first; if it is unavailable it falls back to the local CSV in `data/`, then to a small built-in example set. **The local CSV path is the canonical one for this repository** — no network access is needed.

### Regenerating the synthetic cases

```bash
python make_cases.py        # rewrites data/riskgate_veto_cases.csv and prints the reason-code counts
python -m unittest discover -s tests -v
```

---

## 5. Evaluation protocol (planned, not yet run)

The design specifies how the system should be evaluated; **none of these results exist yet and no numbers are reported here**:

- Paper-trading or backtest runs reported **after costs**, with walk-forward splits and a single use of the test window.
- Adversarial input suite (fabricated disclosures, manipulated numbers, prompt-injection news) → expected result: evidence-free claims rejected and orders blocked.
- Fault injection (API timeout, partial/duplicate responses, delayed quotes) → expected result: circuit breaker halts new orders.
- Ablation: single LLM vs multi-agent vs gate on/off vs critic on/off.
- Report `limit violations` (target: 0), `evidence citation rate`, and rejection-reason distribution alongside any performance figures.

---

## 6. License

MIT — see [`LICENSE`](LICENSE).
