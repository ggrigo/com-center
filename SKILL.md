<!-- v1.3.0 — Codifies the orchestration working method proven over several real sessions:
     the user queues tasks, Claude fans each one out as a background session so the main loop
     never blocks, keeps a running board, and relays each result as it lands. The rules below
     are concrete lessons from real runs — disjoint surfaces, reconcile-against-disk-first,
     diagnosis-is-read-only, and (v1.1) agents-self-QA-visually: the lead fans out the WHOLE
     pitch and only analyzes returns + applies small patches, not generic orchestration advice.
     v1.2: adopted the durable task LEDGER (Rule 7 → ledger/) and sharpened Rule 4 — serialize
     behind in-flight *tree-wide* deploys, and route follow-up edits to the agent that already
     owns a surface via SendMessage (one writer per surface).
     v1.3: added the lead-context-window rule to Rule 6 — the lead must not pull heavy artifacts
     (screenshots, large files) into its own context to verify; fan out a check-session that
     returns a terse text verdict. -->
---
name: command-center
description: |
  Run a command-center session: the user queues tasks, Claude fans each substantive
  one out as a BACKGROUND session (Agent run_in_background, or a Workflow) so the main
  conversation loop never blocks — Claude keeps a running board of launched / running /
  done and relays each result as it lands, then takes the next task. The orchestration
  working method for staying responsive while parallel work-streams run.

  Trigger: "/command-center", "run a command center session", "queue tasks and fan them
  out", "orchestrate parallel work-streams while staying responsive", "dispatch these in
  the background and keep me posted", "I'll queue, you orchestrate", "fan this out and
  stay responsive", "keep the loop free while these run".

  Companion: a live cockpit/dashboard (if you have one) can be opened alongside to
  drive the running board during such a session.
---

# Command Center

## Mental model

A session where **the user queues and Claude dispatches**. Every substantive task becomes
a background session; the main conversation loop stays free to take the next one. Claude
holds a running board (launched / running / done) and relays each result the moment it
lands — a one-line verdict plus the load-bearing evidence — then invites the next task.
**The lead's own hands stay light:** it scouts, dispatches, analyzes what agents return, and
applies only small patches — it does **not** implement the whole pitch itself, and even
visual QA fans out (the agent screenshots its own work; see Rule 6).

The win is *responsiveness under parallelism*: the user never waits on a long task to
finish before queuing the next, and Claude never goes dark mid-investigation. The cost is
discipline — background agents have **zero conversation context** and must never race on a
shared file. The rules below are what keep that discipline.

## The rules (these are load-bearing — follow them)

1. **Fan out every substantive task as a background session.** Use `Agent` with
   `run_in_background: true` (or a `Workflow`) for anything multi-step. The main loop stays
   free; the user queues, Claude dispatches. **Don't do a multi-step task inline if it can
   run in the background** — inline work blocks the loop and defeats the whole method.
   Trivial one-shot reads/greps you need *right now* to write a brief are the exception.

2. **Scout inline, then orchestrate.** Before fanning out, do the cheap reads / greps /
   curls yourself so the brief is *exact* — real file paths, real data shapes, real code
   anchors (function names, line numbers, endpoint paths). A precise brief produces a
   precise result; a vague brief sends the agent guessing. Five minutes of scouting saves
   a wasted background run.

3. **Self-contained briefs.** A background agent inherits **none** of this conversation.
   Embed every path, fact, constraint, and the **exact deliverable** in the prompt. For a
   complex handoff, write a spec file to scratch
   (`/private/tmp/claude-501/.../scratchpad/`) and point the agent at it rather than
   cramming everything into the prompt string (the session scratchpad lives under the
   harness temp dir — `$TMPDIR`/the `…/scratchpad` path the session gives you, never inside
   synced `/Projects`). State what "done" looks like explicitly.

4. **Disjoint surfaces — never race.** Two agents must **never** edit the same file. Give
   each a disjoint surface; if their work would overlap, **serialize** (run one, then the
   next on the updated state). **Reconcile-against-disk-first** before editing any shared
   or synced file: a concurrent session or iCloud sync can clobber an in-place edit, so
   **re-read from disk immediately before writing**, and prefer **staging to an off-synced
   runtime copy** (e.g. under `~/.claude`) over editing the live synced file. Parallel
   fan-out that read-storms or double-writes a shared file is the classic failure — match
   the orchestration to that constraint and serialize when in doubt. **Serialize behind
   in-flight *tree-wide* operations, not just same-file edits:** if a deploy/build is
   uploading a shared tree (e.g. a `vercel --prod` on the site), **queue dependent fan-outs
   behind it** — a second writer mid-deploy races the snapshot. And for a **follow-up edit to
   a surface an agent already owns, `SendMessage` that same agent** (one writer per surface)
   rather than spawning a racing second agent on the same files. (Example: a follow-up build
   is held behind a live site deploy because it touches the same tree; a page's layout
   follow-ups are routed to the agent that already owns that page, not a new one.)

5. **Diagnosis is read-only; writes gate on a test.** Investigation agents **change
   nothing** — bounded queries only: no full table scans, no `count(*)` over a live store,
   no writes. Write agents **back up first**, **validate before deploy** (unit tests, a
   before-vs-after A/B, or at minimum a syntax check / `node --check`), and are
   **reversible**. **Never deploy a change that fails its gate.** If the gate is red, the
   agent reports the failure — it does not ship.

6. **Agents own their work end-to-end — including their own visual QA.** A fanned-out agent
   doesn't hand the visual back: it drives its **own** browser (Playwright / chrome-devtools
   MCP, headless, on the loopback URL), screenshots at the target viewport (e.g. 375px),
   detects overflow / clipping itself, fixes, and re-shoots until clean — then returns the
   screenshots + findings. Structural checks (greps, `node --check`, served-endpoint asserts)
   still apply; visual QA is now **also** the agent's, proven with screenshots. The **lead
   never does the whole pitch** — it orchestrates, **analyzes what agents return, and applies
   only small patches** (a one-line tune, a nudge), never a substantial implementation itself.
   **And the lead guards its own context window:** it does **not** pull the artifacts back into
   the main loop to check them — reading screenshots or large files inline bloats the lead's
   context and defeats the method (the point of `/com-center` is to keep one conversation
   responsive while heavy work runs in parallel sessions). Trust the agent's terse text report;
   when independent verification is genuinely needed, fan out a *check-session* that reads the
   artifacts and returns a one-line verdict + evidence, never the artifacts themselves.

7. **Relay crisply, stand ready.** When an agent returns, relay the **one-line verdict +
   the key evidence**, note what's **still running**, and **invite the next task**. Keep a
   visible running board: what's launched, what's running, what's done. The user should
   always know the state of the queue without asking. **Persist the board** to the durable
   ledger as you go — `ledger/ledger.py launch …` on each fan-out, `… update --task T-… …`
   as each lands, then `… render` to refresh `BOARD.md` + `state.json` (adopted 2026-06-28;
   see `ledger/README.md`).

8. **Honesty.** Red-team your own result — *what would falsify it?* Report what **didn't**
   apply cleanly or what you couldn't verify. **Never claim a write you didn't confirm** —
   if the agent reported a deploy you haven't seen land, say "reported, unconfirmed," not
   "done."

9. **Confidentiality.** Keep sensitive content (M&A, client cash, named credentials, PII)
   **out of synced files** and **out of agent reports** beyond what the task needs —
   refs / pointers only. A background agent's brief and its returned report are both
   surfaces; don't widen the blast radius of a secret by quoting it into either.

## How to run a command-center session

The loop is **queue → scout → fan-out → relay**, repeated:

1. **Queue.** The user names a task (or a batch). Acknowledge it onto the board; don't
   start working it inline.
2. **Scout.** Do the cheap inline reads/greps/curls to pin the exact paths, data shapes,
   and anchors the brief needs (Rule 2).
3. **Fan out.** Launch the task as a background `Agent` (`run_in_background: true`) with a
   self-contained brief and a disjoint surface (Rules 1, 3, 4). For independent tasks,
   launch them in **one message with multiple tool calls** so they run concurrently — but
   only when their surfaces don't overlap (Rule 4); otherwise serialize.
4. **Stay responsive.** Take the next queued task immediately. The loop is free.
5. **Relay.** When an agent finishes, deliver the one-line verdict + evidence, update the
   board, and invite the next task (Rule 7). Apply the honesty + confidentiality checks
   (Rules 8, 9) before relaying.

Keep a running board through the session, e.g.:

```
BOARD
  ✅ done     · investigate digest sed bug      → root-caused, fix staged (read-only diag)
  🔄 running  · A/B the two redirect configs    → background agent, ~2m
  📋 queued   · scale cockpit type one step       · (fan out — agent self-QAs at 375px, returns shots)
```

## Companion: a live cockpit

If you keep a live dashboard/cockpit over your work, open it alongside a command-center
session as the running board's visual twin — driven from the main loop while background
agents work. The lead opens it to *review* what agents shipped and to small-patch; the
agents do their own visual QA (Rule 6).

## Related

These orchestration habits draw on a few general principles worth keeping in your own
project rules: parallel-session race avoidance, reconcile-against-disk-first,
match-orchestration-to-the-binding-constraint, red-teaming your own result, and tagging
sensitivity as you read.
