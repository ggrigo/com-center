# Fan-out task ledger — persistent running board

A small, dependency-free ledger for a command-center session. The chat board (what's
launched / running / done) is ephemeral — it dies with the session. This is its durable
twin: an append-only event log plus a rendered board and a machine snapshot.

`SKILL.md` Rule 7 ("Relay crisply, stand ready") points the lead here — append a `launch`
event on each fan-out, an `update` event as each task lands, then `render` to refresh
`BOARD.md` + `state.json`.

## House style

Append-only JSONL (source of truth) + a rendered human view + a `state.json` machine
snapshot, produced by a read-only stdlib renderer that fail-softs and exits 0:

- `ledger.jsonl` — append-only **event** log, the source of truth. Ships empty.
- `BOARD.md` — the rendered running board, one section per run, newest first. A projection
  — never hand-edited; regenerate with `ledger.py render`. (Generated on first render.)
- `state.json` — machine snapshot (counts + per-task current state). A UI/monitor reads
  **this**, never the markdown. (Generated on first render.)
- `ledger.py` — stdlib-only writer + read-only renderer; fail-soft on a bad jsonl line.

## Record schema

The jsonl is **event-sourced**: each line is an event; a *task* is the fold of all events
sharing a `task_id` (later scalars win; `artifacts` / `decisions` accumulate). A status
change is a **new line**, never an in-place edit — so concurrent sessions can't clobber
each other's rows.

**Event kinds:** `run-open` · `launch` · `update` · `run-close`.

A folded **task** carries: `task_id` (`T-<8hex>`), `run`, `parent_id` (lineage),
`pattern`, `slug`, `summary`, `surface` (the disjoint surface the task owns),
`session_kind` (`chip` | `background-agent` | `workflow` | `inline`), `session_id`,
`status` (`launched` → `running` → `done` | `killed` | `blocked`), `verdict`,
`artifacts[]`, `decisions[]` (`"what chose | why/effect"`), `started_at` / `ended_at`,
`tokens`.

Run rows (`run-open` / `run-close`) carry `run`, `pattern`, `opened_at` / `closed_at`,
`notes[]`.

## How the lead writes to it during a live session

```bash
# Open the run (optional bookend):
ledger.py run-open --run R-2026-06-28 --pattern com-center --note "feature fan-out"

# On every fan-out — append a launch event; capture the printed task_id:
ledger.py launch --pattern com-center --run R-2026-06-28 --slug fix-search \
  --summary "redesign the search index" --surface app/search \
  --session-kind background-agent

# As it lands — update the same task (a new line, not an edit):
ledger.py update --task T-... --status done --verdict "..." \
  --artifact docs/HANDOVER-fix-search.md --decision "chose X | effect Y"

# Render any time to refresh the durable board + snapshot:
ledger.py render            # writes BOARD.md + state.json, prints the board

# Close the run when the session wraps:
ledger.py run-close --run R-2026-06-28 --note "reconciled"
```

The chat board stays the live UX; this is its persistent mirror.

## Querying

- **Board view:** `ledger.py render` → `BOARD.md`, grouped by run (newest first).
- **History:** `ledger.jsonl` is the full event stream — `rg` / `jq` it for any task, run,
  decision, or surface. `state.json` is the folded current snapshot for a UI/monitor.
