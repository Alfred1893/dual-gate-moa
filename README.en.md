# Dual-Gate-MoA · An Agent Workflow Architecture

[![Code License: MIT](https://img.shields.io/badge/code-MIT-blue.svg)](./LICENSE)
[![Docs License: CC BY 4.0](https://img.shields.io/badge/docs-CC%20BY%204.0-lightgrey.svg)](./LICENSE-docs.md)
[![PRD: self-contained](https://img.shields.io/badge/PRD-self--contained-brightgreen.svg)](./dual-gate-replication-prd.md)

[中文 README](./README.md)

> Two gates around every LLM agent task, with a multi-candidate competition in between for high-stakes deliverables: recon before work starts, an independent final check before anything ships. Enforced by hooks, not by hoping the model remembers.

## Five terms, in plain words

- **Agent** — a way of working where a large language model (LLM) plans its own steps, calls tools, and carries a task end to end: an AI assistant that does the work itself.
- **Subagent** — a specialist the main agent hires for one job. It works in its own isolated context and reports back. The scout and the checker in this project are both subagents.
- **Hook** — a small script the host software runs at fixed moments, e.g. "every time the user submits a message." It fires on schedule whether or not the model remembers.
- **Harness** — the host environment the agent runs in (Claude Code, Cursor, ...), which provides mechanism-level features like hooks and subagents.
- **MoA** (Mixture-of-Agents) — several models each draft a complete answer to the same task; an aggregator then rewrites them into one final version better than any single draft. Think of an editorial desk working from three independent drafts.

## Why this exists

LLM agents fail at two predictable moments.

At the entry: the agent starts working immediately — public facts unchecked, user constraints unasked — and the missing context turns into directional rework. At the exit: the answer ships without an independent check, so factual errors, off-target answers, and quiet omissions flow straight to the user, who ends up doing the QA.

Writing "please confirm requirements first" into a prompt is a soft reminder, and it dilutes as context grows. To make critical actions fire reliably, move them out of the model's memory and into the harness's mechanism layer.

That is what Dual-Gate-MoA does: a research gate at the entry, a QA gate at the exit, and a multi-candidate competition in between for deliverables that deserve it. The dual-gate core installs on its own; MoA is an optional extension module (PRD §14). The complete form is the repository name itself: `dual-gate-moa`.

## Design philosophy

One line: **mandatory at the process layer, restrained at the content layer.**

Mandatory, because triggering is done by hooks, not by the agent's memory. The entry `UserPromptSubmit` hook (fires on every user message) injects the recon-first rule with 100% fidelity; the exit Stop hook (fires when the agent tries to end its turn) blocks any turn that lacks a QA verdict, force-releasing only after 8 consecutive blocks to avoid deadlock.

Restrained, because once triggered, how much to do is left to judgment. The scout returns in seconds when context is already sufficient; the checker can PASS in one shot; chit-chat and trivial lookups take a zero-overhead exemption path.

One model policy runs through it all: **judgment-dense nodes always get the strongest model at hand.** The aggregator (`moa-aggregator`) and the final checker (`qa-checker`) are pinned via `model: inherit` + `effort: max` to the strongest tier available in the main session — judgment never degrades, and it upgrades automatically as models improve. The three proposers are deliberately mixed across model tiers and solving angles (default A/A/B lineup: Sonnet·max ×1 + Opus·xhigh ×2 — two solve straight, one goes contrarian; a paper-faithful all-top-tier variant is one switch away), so candidate diversity comes from construction, not luck.

The gates don't trust the model's memory. They do trust its judgment. Since v1.7 there is one more clause: **the gates don't trust that a model will finish, either.** Real-incident forensics showed that a deep-thinking-tier model can fall into runaway thinking on heavy task packages — burning the entire output window on reasoning without emitting a single line of prose. The fix is engineering, not hope: background dispatch (one hung worker no longer freezes the whole turn), a watchdog timer (hangs get discovered on schedule, not when the user notices), and tail hedging (a straggler triggers a substitute; first to finish wins) — the hedged-request discipline from Google's *The Tail at Scale*.

## How it runs (overview)

Four phases per task.

**Entry.** `research-gate.sh` injects the process rule when a message is submitted; the main agent delegates to the scout, `research-scout`, which works in an isolated context and covers four classes of information — the web, local files, long-term memory, and what only the user can supply — plus a routing verdict on whether the task warrants MoA. It prices attention explicitly — interrupting the user once costs roughly 30K tokens' worth of attention (a token is the unit models use to measure text) — so gaps it can reasonably assume are filled and logged for the user's veto; only unavoidable questions go back.

For complex tasks the entry escalates into a **Grill loop** (PRD §15, borrowing the philosophy of Matt Pocock's grill-me): the scout grades task complexity and emits a tiered questioning plan; the main agent then interviews the user wave by wave — one question at a time, each carrying a recommended answer to veto rather than a blank to fill, ordered by dependency, stopping the moment the task is clear enough. Simple tasks are exempt from the grilling; the baseline recon never is — *always trigger first, then judge the exemption.*

**Execution — escalating to a competition when it matters.** Ordinary tasks run straight off the recon brief. High-stakes text deliverables enter MoA: three proposers draft complete candidates in parallel in the background — two solve the task straight, one takes a deliberately contrarian line. A local similarity check catches look-alike drafts before they waste the competition; then the aggregator compares dimension by dimension and rewrites — not stitching, not voting — into a final draft meant to beat every individual candidate. This is Self-MoA ([arXiv:2502.00674](https://arxiv.org/abs/2502.00674), TMLR) engineered into a workflow.

Since v1.8 the fan-out phase runs as a **deterministic Workflow script** (`moa-fanout.workflow.js`, embedded in PRD §14.X): the parallel dispatch, collection ladder, hedge substitution, and similarity check are all code — no steps to skip. Orchestration moves from "the model faithfully following prose" to deterministic control flow; the main session arms a watchdog in the same turn, so a hung proposer is discovered on schedule, stopped, and substituted — and in the worst case the run degrades gracefully to the candidates that did arrive, declared honestly at delivery. (The script's first real production run has its own review slot in the PRD §9-7 observation window — claims aligned with measurements, applied to itself too.)

**Exit.** The checker, `qa-checker`, re-reads the original request and evaluates compliance, factuality, and completeness, with a machine-readable verdict on its first line: `PASS`, `PASS WITH FIXES`, or `FAIL`. Failures enter a check-fix-recheck loop, at most three rounds. If the deliverable came from MoA, must-fix items go back to the aggregator through a continued chat — revise the draft, don't rerun the contest.

**Audit.** `subagent-telemetry.sh` / `.py` write every subagent's real verdict into `gate-events.jsonl`, an append-only event log. A session that claims a QA pass without a matching checker verdict is exposed by cross-checking. The gates themselves are gated. Since v1.6 the cross-check no longer depends on anyone remembering: `reconcile.py` (shipped in this repo) turns the analysis recipe into one command — bare-release list, entry-side suspected skips, current health baseline, extension-module observation windows — run weekly by a persistent scheduled task that only notifies when a new violation appears. On its first day in production it caught real violations. **A gate that catches its own misses is not embarrassing; it is the point.**

A living-docs gate, `prd-sync-gate.sh`, keeps the spec honest: change a mechanism file and the PRD (product requirements document) and Changelog must follow. The PRD, `dual-gate-replication-prd.md` v1.8 (2026-07-24), is self-contained — idempotent (safe to run twice) install, executable verification, a full trail of ADRs (architecture decision records, including forensics and decision records of every real incident), and a degradation matrix for non-Claude-Code harnesses (§11) in one document. Hand it to any agent and it can replicate a running instance.

```
user message
  │
  ▼ UserPromptSubmit hook ─▶ research-gate.sh: inject the recon-first rule (100%)
  ▼
main agent ──delegates──▶ research-scout (isolated context; fast-path exit / gap list / tiered question plan)
  │                        └─ complex task → Grill loop: wave-by-wave questioning, stop when clear
  ▼ execute the task… (high-stakes text → MoA: Workflow-orchestrated proposers ×3 in background
  │                    + watchdog/hedging → similarity check → aggregator)
  │            (every subagent stop fires SubagentStop)
  │                └─▶ subagent-telemetry: record real verdicts → gate-events.jsonl
  ▼
main agent tries to end the turn
  │
  ▼ Stop hooks (all run, in order)
  ├─ qa-gate.sh: does the last line carry [QA-PASS]/[QA-EXEMPT: reason]?
  │    ├─ yes → release (telemetry: pass/exempt)
  │    └─ no  → block: substantive delivery → run qa-checker (fix & recheck on FAIL) → [QA-PASS];
  │             exempt cases → [QA-EXEMPT: reason]
  └─ prd-sync-gate.sh: mechanism files newer than the PRD?
       └─ yes → block until PRD + Changelog are synced
```

## Components

| Component | Kind | What it does |
|---|---|---|
| research-scout | subagent (the scout) | Pre-work recon across four info classes (web / local / memory / user-only); returns a research brief + tiered Grill question plan + MoA routing verdict |
| qa-checker | subagent (the checker) | Pre-delivery final check across compliance / factuality / completeness; emits `QA VERDICT` |
| research-gate.sh | UserPromptSubmit hook | Injects the "recon before execution" rule on every user message |
| qa-gate.sh | Stop hook | Blocks turn-end unless a `[QA-PASS]`/`[QA-EXEMPT]` statement is present |
| subagent-telemetry.sh / .py | SubagentStop hook | Records real subagent verdicts to telemetry, catching "claimed but never checked" |
| prd-sync-gate.sh | Stop hook | Living-doc gate: blocks the turn if mechanism files are newer than the PRD |
| gate-events.jsonl | data file | Append-only telemetry log for retrospectives and cross-checking |
| reconcile.py | offline audit script | The §9 analysis recipe as code: bare-release list / FAIL-rush alerts / entry-side suspected skips / health baseline / observation windows. Shipped in this repo; run it weekly |

The MoA extension (PRD §14) adds five agent definitions — `moa-proposer-a` (Sonnet·max), `moa-proposer-a-opus` and `moa-proposer-b-opus` (Opus·xhigh; the default A/A/B lineup), `moa-proposer-b` (reserve tier), `moa-aggregator` — plus an orchestration manual (SKILL.md), the deterministic Workflow script (`moa-fanout.workflow.js`), a similarity-check script, and regression cases. The Grill loop (PRD §15) is an entry-side extension with zero new files — it upgrades the scout and the entry injection rule in place.

## Quick start

The core artifact is one file: the self-contained replication PRD — [`dual-gate-replication-prd.md`](./dual-gate-replication-prd.md). Every mechanism file is embedded verbatim, with idempotent install steps and an executable verification protocol.

**No coding required.** If you use an AI coding assistant (Claude Code, Codex, Cursor, ...):

1. Hand it the entire `dual-gate-replication-prd.md` (the PRD is written in Chinese; agents read it fine).
2. Say:

```text
Please follow §0 of this PRD and replicate the mechanism in my environment.
```

The agent reads the design decisions, adapts paths and tools to your machine, installs the files, and runs the verification protocol in §8. The PRD is written for agents to read — you just forward it. A replication that skips verification counts as failed (§0 says so explicitly).

- Manual install for engineers: PRD §7.
- Non-Claude-Code environments: §11 maps five abstract contracts (entry injection, exit interception, independent checker, verdict telemetry, living-doc sync) to degradation paths.
- Full form with MoA: install the dual-gate core first, then add the MoA extension per §14.

## Verification protocol (summary)

PRD §8 ships four executable checks; a replication must run them:

- **V1** qa-gate scenarios: five mocked cases (markers pass, missing marker blocks, quoted markers don't leak, continuation passes).
- **V2** telemetry parsing unit test: feed a sample transcript, confirm the verdict line lands in telemetry.
- **V3** end-to-end: one minimal real check; verdict, telemetry, and release must agree.
- **V4** living-doc gate: touch a mechanism file to confirm the block, touch the PRD to confirm release.

## Production numbers (including one self-correction)

The early four-week dataset (2026-06-06 to 07-02, 829 events) used to be this project's main evidence: 50% of 112 final checks produced substantive-change signals, 39 delivery sessions with zero bare releases, 30% of recon delegations catching input gaps, about two thirds of turns exempted at zero cost.

**Then the mechanism's own audit called it out.** After an environment migration in mid-July 2026, a multi-agent deep audit (PRD v1.6) found that the raw telemetry behind those four weeks had not survived the migration — the numbers were no longer reproducible or independently verifiable on the new machine. Worse: within the first three days of the new telemetry line, reconciliation caught real bare-release cases, directly contradicting the historical "zero bare releases" claim.

The resolution is written into PRD §12 as a data-provenance note: the old numbers are demoted to "historical reference from the pre-migration environment, no longer evidence of current state"; the new telemetry line rebuilds the baseline from zero, with `reconcile.py` reconciling weekly. **For a mechanism whose pitch is "the gates themselves are gated," the most convincing evidence is not perfect numbers — it is that it actually caught its own problem and kept the record in plain sight.** Steady-state readings on the new line (as of 2026-07-24): exemption share ~71% (the restraint layer on target), block share down to ~5%, and a check-revision signal rate of ~39% (vs. ~50% historically — the new line is still accumulating samples).

## Evolution: v1.3 → v1.8 (July 2026)

Five iterations in the two weeks after open-sourcing, each driven by a real production event (full decision trail in the PRD Changelog):

- **v1.4 · The Grill loop** — the entry upgraded from a one-shot gap list to complexity-tiered, multi-wave questioning: always trigger first, then judge the exemption; questioning depth scales with the task.
- **v1.5 · Thinking-depth tiers** — judgment nodes pinned to max; generation nodes split into per-tier definition files (the harness cannot override thinking depth at spawn time — an engineering constraint that forced the design).
- **v1.6 · The multi-agent deep audit** — MoA auditing MoA itself: nine optimizations adjudicated (eight executed, one deferred pending data), including reconciliation-as-code (`reconcile.py`), claims aligned with measurements, and honest provenance for historical data.
- **v1.7 · The stability overhaul** — driven by a real 13-hour task freeze (runaway proposer thinking × foreground blocking): background dispatch + watchdog + tail hedging + a retry/hedge split, with an effect-first degradation ladder.
- **v1.8 · Deterministic orchestration** — the fan-out phase handed to a Workflow script (code-enforced, skip-proof, resumable); weekly reconciliation wired to a persistent scheduled task; telemetry conclusions fed back into long-term memory.

The common theme: **every layer of "this should happen" got replaced by "this must happen."**

## How it differs

Most agent quality-gate projects concentrate on the exit: review, test, block after the work is done. Valuable — but it mainly answers "is it wrong now that it's done."

Dual-Gate-MoA also answers: **did it go off course before it started?**

1. The entry gate sits up front. The scout doesn't just look things up; it judges whether the task is ready to start and which questions must go back to the user. A survey in July 2026 found 71 related repositories crowding the exit-gate space, and the pre-execution research-recon gate essentially empty.
2. It doesn't hard-block everything. The principle is not "always run the heaviest process" but "always pass through a mechanical decision" — about two thirds of turns exempted at zero cost.
3. It audits the gates, not just the deliverables. `gate-events.jsonl` supports cross-checking that catches "claimed a check, never ran one."
4. It ships as one self-contained PRD plus hooks, subagents, telemetry, and a verification protocol. The living-docs gate keeps PRD and Changelog in sync; the whole document, handed to any agent, replicates a working instance.

A note on the name: on GitHub, `dual-gate` had zero naming collisions in the agent/LLM space — every repo with that name is about semiconductors. Fittingly, a dual-gate MOSFET means two gates controlling one channel: the same shape as this architecture.

## License

- **Code** (all scripts and configs embedded in the PRD): [MIT](./LICENSE)
- **Documentation** (PRD prose, README, other explanatory text): [CC BY 4.0](./LICENSE-docs.md)

Fork, adapt, redistribute freely. When reusing the documentation, credit **Alf (WeChat Official Account: 数智化之心)** and link back to this repository.

## About the author

Alf (GitHub: [Alfred1893](https://github.com/Alfred1893)) is an enterprise digital-intelligence practitioner and AI product manager. This project grew out of quality engineering for his everyday agent workflows.

Design notes, architecture retrospectives, and future iterations are published on his WeChat Official Account **数智化之心** ("The Heart of Digital Intelligence"), which covers enterprise digital-intelligence strategy and architecture. Its slogan: 「在变与不变之间，构建数智化转型之道」 — *between what changes and what endures, build the way of digital-intelligence transformation.* The writing takes an enterprise-intelligence-architect's view, connecting business, technology, and organization to help companies and individuals build sustainable transformation paths.

Three columns: **建设之道** (how to build: AI-native organizations and application architecture), **能力进化** (how to grow: the craft of AI and B2B product managers, plus the software-engineering literacy AI-native managers need), and **一线观察** (field notes: enterprise-software go-to-market, digital-intelligence product watch).

It is written for digital-intelligence strategy and architecture leads, senior managers, founders, and anyone curious about the transformation — covering the product, management, and strategy problems of digital marketing, intelligent manufacturing, data analytics, and similar scenarios. Recruiters and HR professionals who follow this space are welcome to reach out.

<p align="center">
  <img src="./assets/wechat-shuzhihuazhixin.png" alt="WeChat Official Account: 数智化之心" width="360" />
</p>
