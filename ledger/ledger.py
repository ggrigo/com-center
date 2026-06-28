#!/usr/bin/env python3
"""
ledger.py — the unified fan-out task ledger writer + renderer.

A persistent ledger for a fan-out / command-center session — queue -> scout ->
fan-out -> relay, with a running board (see ../SKILL.md, Rule 7).

The chat board is ephemeral; THIS is the durable twin. The LEAD appends a row
when it launches a task and updates that row when the task lands — so the whole
run (every dispatch, verdict, artifact, decision) survives the session.

House conventions matched (append-only JSONL + a rendered view + a machine
snapshot, produced by a read-only stdlib monitor that fail-softs and exits 0):
  - append-only JSONL is the source of truth (ledger.jsonl)
  - one rendered human view (BOARD.md) + a machine snapshot (state.json)
  - stdlib only, fail-soft, exits 0; never the source of truth itself — a
    projection of the JSONL.

The JSONL is EVENT-sourced (append-only, never rewritten). A "task" is the
fold of all events sharing a task_id; the renderer replays them to current
state. So a status update is a NEW line, not an in-place edit — concurrent
sessions never clobber each other's rows (the parallel-session-races lesson).

Usage
  # append a launch event (returns the task_id on stdout)
  ledger.py launch --pattern com-center --run R-2026-06-28 --slug fix-search \
      --summary "redesign the search index" --surface app/search \
      --parent R-2026-06-28 --session-kind background-agent

  # update a task as it progresses / lands
  ledger.py update --task T-... --status done \
      --verdict "query fix shipped, live-verified" \
      --artifact docs/HANDOVER-fix-search.md \
      --decision "index = reserved-slot blend | live before sign-off"

  # render the board + refresh state.json (read-only over the jsonl)
  ledger.py render            # prints BOARD.md to stdout, writes BOARD.md + state.json
  ledger.py render --report   # also prints a one-line human summary

  # open / close a whole run (optional bookends; a run groups its tasks)
  ledger.py run-open  --run R-2026-06-28 --pattern com-center --note "feature fan-out"
  ledger.py run-close --run R-2026-06-28 --note "ledger reconciled"

Files (all beside this script):
  ledger.jsonl   append-only event log (source of truth)
  BOARD.md       rendered running board (one section per run; latest first)
  state.json     machine snapshot (counts + per-task current state)

STARTER STATUS: scaffold for review, not yet wired into either skill. The LEAD
calls it by hand during a session; adoption (auto-append from the skills) is a
follow-up the owner approves.
"""
import argparse
import datetime
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
JSONL = os.path.join(HERE, "ledger.jsonl")
BOARD = os.path.join(HERE, "BOARD.md")
STATE = os.path.join(HERE, "state.json")

SCHEMA_VERSION = 1
PATTERNS = ("stark", "com-center")
# launched -> running -> done | killed | blocked
STATUSES = ("launched", "running", "done", "killed", "blocked")
STATUS_ICON = {
    "launched": "🚀",
    "running": "🔄",
    "done": "✅",
    "killed": "🛑",
    "blocked": "⛔",
    "unknown": "❓",
}


def now_iso():
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def new_task_id(run, slug):
    """Stable-ish short id: T- + first 8 hex of sha1(run|slug|time)."""
    seed = f"{run}|{slug}|{now_iso()}"
    return "T-" + hashlib.sha1(seed.encode()).hexdigest()[:8]


def append(event):
    """Append one event dict as a JSON line. The only writer to the jsonl."""
    event.setdefault("recorded_at", now_iso())
    event.setdefault("schema_version", SCHEMA_VERSION)
    with open(JSONL, "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def read_events():
    """Read the append-only log, fail-soft on a bad line."""
    if not os.path.exists(JSONL):
        return []
    out = []
    with open(JSONL, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                out.append(json.loads(ln))
            except json.JSONDecodeError:
                # fail-soft: skip a corrupt line rather than crash the render
                continue
    return out


def fold(events):
    """
    Replay events -> current state. Returns (tasks, runs).
    A task is the fold of all events with the same task_id; later events win
    for scalar fields, list fields (artifacts, decisions) accumulate.
    """
    tasks = {}
    runs = {}
    for e in events:
        kind = e.get("event")
        if kind in ("run-open", "run-close"):
            run = e.get("run")
            if not run:
                continue
            r = runs.setdefault(run, {"run": run, "pattern": e.get("pattern"),
                                      "opened_at": None, "closed_at": None,
                                      "notes": []})
            if kind == "run-open":
                r["opened_at"] = e.get("recorded_at")
                if e.get("pattern"):
                    r["pattern"] = e["pattern"]
            else:
                r["closed_at"] = e.get("recorded_at")
            if e.get("note"):
                r["notes"].append(e["note"])
            continue

        tid = e.get("task_id")
        if not tid:
            continue
        t = tasks.setdefault(tid, {
            "task_id": tid, "run": None, "parent_id": None, "pattern": None,
            "slug": None, "summary": None, "surface": None, "session_kind": None,
            "session_id": None, "status": "unknown", "verdict": None,
            "artifacts": [], "decisions": [], "tokens": None,
            "started_at": None, "ended_at": None,
        })
        if kind == "launch":
            t["started_at"] = t["started_at"] or e.get("recorded_at")
            t["status"] = e.get("status", "launched")
        # scalar fields: last non-null wins
        for k in ("run", "parent_id", "pattern", "slug", "summary", "surface",
                  "session_kind", "session_id", "verdict", "tokens", "status"):
            if e.get(k) is not None:
                t[k] = e[k]
        # list fields accumulate (dedup, preserve order)
        for k in ("artifacts", "decisions"):
            for v in e.get(k, []) or []:
                if v not in t[k]:
                    t[k].append(v)
        if e.get("status") in ("done", "killed"):
            t["ended_at"] = e.get("recorded_at")
    return tasks, runs


def cmd_launch(a):
    tid = a.task or new_task_id(a.run or "norun", a.slug or "task")
    ev = append({
        "event": "launch", "task_id": tid, "run": a.run,
        "parent_id": a.parent, "pattern": a.pattern, "slug": a.slug,
        "summary": a.summary, "surface": a.surface,
        "session_kind": a.session_kind, "session_id": a.session_id,
        "status": "launched",
    })
    print(tid)
    return ev


def cmd_update(a):
    if not a.task:
        sys.exit("update needs --task")
    ev = {"event": "update", "task_id": a.task}
    for k in ("status", "verdict", "tokens", "session_id", "surface", "summary"):
        v = getattr(a, k, None)
        if v is not None:
            ev[k] = v
    if a.artifact:
        ev["artifacts"] = a.artifact
    if a.decision:
        ev["decisions"] = a.decision
    append(ev)
    return ev


def cmd_run_open(a):
    return append({"event": "run-open", "run": a.run, "pattern": a.pattern,
                   "note": a.note})


def cmd_run_close(a):
    return append({"event": "run-close", "run": a.run, "note": a.note})


def build_state(tasks, runs):
    counts = {"total": len(tasks)}
    for s in STATUSES:
        counts[s] = sum(1 for t in tasks.values() if t["status"] == s)
    by_pattern = {}
    for t in tasks.values():
        by_pattern[t["pattern"] or "unknown"] = by_pattern.get(t["pattern"] or "unknown", 0) + 1
    open_n = counts.get("launched", 0) + counts.get("running", 0) + counts.get("blocked", 0)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now_iso(),
        "counts": counts,
        "by_pattern": by_pattern,
        "open": open_n,
        "runs": list(runs.values()),
        "tasks": list(tasks.values()),
    }


def render_board(tasks, runs):
    lines = ["# Fan-out task ledger — running board",
             "",
             f"> Rendered {now_iso()} from `ledger.jsonl` (append-only source of truth). "
             "Do not hand-edit — re-run `ledger.py render`.",
             ""]
    # group tasks by run; runs newest-first by opened_at (None last)
    by_run = {}
    for t in tasks.values():
        by_run.setdefault(t["run"], []).append(t)

    def run_sort_key(rk):
        r = runs.get(rk, {})
        return r.get("opened_at") or ""

    for rk in sorted(by_run, key=run_sort_key, reverse=True):
        r = runs.get(rk, {})
        pat = r.get("pattern") or (by_run[rk][0]["pattern"] if by_run[rk] else "")
        closed = " · CLOSED" if r.get("closed_at") else ""
        hdr = f"## {rk or '(no run)'}"
        if pat:
            hdr += f"  · {pat}"
        hdr += closed
        lines.append(hdr)
        if r.get("notes"):
            lines.append(f"_{' / '.join(r['notes'])}_")
        lines.append("")
        lines.append("| Task | Status | Slug / summary | Surface | Verdict | Artifacts | Decisions |")
        lines.append("|---|---|---|---|---|---|---|")
        for t in sorted(by_run[rk], key=lambda x: x.get("started_at") or ""):
            icon = STATUS_ICON.get(t["status"], "❓")
            summ = t.get("slug") or ""
            if t.get("summary"):
                summ = f"{summ} — {t['summary']}" if summ else t["summary"]
            arts = str(len(t["artifacts"])) if t["artifacts"] else "—"
            decs = str(len(t["decisions"])) if t["decisions"] else "—"
            lines.append("| {tid} | {ic} {st} | {summ} | {surf} | {verd} | {arts} | {decs} |".format(
                tid=t["task_id"], ic=icon, st=t["status"],
                summ=(summ or "—").replace("|", "\\|"),
                surf=(t.get("surface") or "—").replace("|", "\\|"),
                verd=(t.get("verdict") or "—").replace("|", "\\|"),
                arts=arts, decs=decs))
        lines.append("")
    return "\n".join(lines) + "\n"


def cmd_render(a):
    events = read_events()
    tasks, runs = fold(events)
    board = render_board(tasks, runs)
    state = build_state(tasks, runs)
    with open(BOARD, "w", encoding="utf-8") as f:
        f.write(board)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    print(board)
    if a.report:
        c = state["counts"]
        print(f"[ledger] {c['total']} tasks · open {state['open']} "
              f"(launched {c.get('launched', 0)} / running {c.get('running', 0)} "
              f"/ blocked {c.get('blocked', 0)}) · done {c.get('done', 0)} "
              f"/ killed {c.get('killed', 0)} · {len(runs)} run(s)", file=sys.stderr)


def build_parser():
    p = argparse.ArgumentParser(description="unified fan-out task ledger")
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("launch", help="append a launch event")
    pl.add_argument("--task", help="reuse an existing task_id (default: generate)")
    pl.add_argument("--pattern", choices=PATTERNS, required=True)
    pl.add_argument("--run", help="run id grouping this task, e.g. R-2026-06-28")
    pl.add_argument("--parent", dest="parent", help="parent/lineage id (run id, or parent task)")
    pl.add_argument("--slug", help="short slug, e.g. cockpit-freshness")
    pl.add_argument("--summary", help="one-line prompt summary")
    pl.add_argument("--surface", help="files/folder the task owns (disjoint-surface)")
    pl.add_argument("--session-kind", dest="session_kind",
                    help="chip | background-agent | workflow | inline")
    pl.add_argument("--session-id", dest="session_id", help="agent/run id if known")
    pl.set_defaults(func=cmd_launch)

    pu = sub.add_parser("update", help="update a task as it progresses/lands")
    pu.add_argument("--task", required=True)
    pu.add_argument("--status", choices=STATUSES)
    pu.add_argument("--verdict", help="one-line result/verdict")
    pu.add_argument("--artifact", action="append", help="repeatable: a file/path produced")
    pu.add_argument("--decision", action="append",
                    help="repeatable: 'what chose | why/effect' (a discretionary call)")
    pu.add_argument("--tokens", type=int, help="tokens spent (if known)")
    pu.add_argument("--session-id", dest="session_id")
    pu.add_argument("--surface")
    pu.add_argument("--summary")
    pu.set_defaults(func=cmd_update)

    pro = sub.add_parser("run-open", help="open a run (optional bookend)")
    pro.add_argument("--run", required=True)
    pro.add_argument("--pattern", choices=PATTERNS)
    pro.add_argument("--note")
    pro.set_defaults(func=cmd_run_open)

    prc = sub.add_parser("run-close", help="close a run (optional bookend)")
    prc.add_argument("--run", required=True)
    prc.add_argument("--note")
    prc.set_defaults(func=cmd_run_close)

    pr = sub.add_parser("render", help="render BOARD.md + state.json from the jsonl")
    pr.add_argument("--report", action="store_true", help="also print a one-line summary to stderr")
    pr.set_defaults(func=cmd_render)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
