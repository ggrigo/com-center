# com-center

**Run a command-center session in Claude Code or Cowork.** You queue tasks; Claude
dispatches each one as a *background* session so the main conversation never blocks, keeps
a running board of what's launched / running / done, and relays each result the moment it
lands — then takes your next task.

The win is **responsiveness under parallelism**: you never wait on a long task to finish
before queuing the next, and Claude never goes dark mid-investigation. The cost is
discipline — background agents have zero conversation context and must never race on a
shared file. The skill's rules are what keep that discipline (disjoint surfaces,
reconcile-against-disk-first, diagnosis-is-read-only, agents-own-their-own-visual-QA).

## Install

### Claude Code

```bash
# Add this repo as a plugin marketplace, then install:
/plugin marketplace add ggrigo/com-center
/plugin install com-center@com-center
```

Or, if your Claude Code version supports the direct GitHub shorthand:

```bash
/plugin install com-center@ggrigo/com-center
```

Then start a session with `/com-center` (optionally with a first task, e.g.
`/com-center do X, then Y`).

### Local / dev

```bash
git clone https://github.com/ggrigo/com-center.git
claude --plugin-dir ./com-center
```

### Cowork

Zip the repo with a `.plugin` extension and upload it via the Cowork Plugins modal →
"Upload plugin".

## Usage

```
/com-center                      # start a command-center session; present the board
/com-center run the queue        # start and queue a first task
```

You queue tasks; Claude scouts each one inline (to write an exact brief), fans it out as a
background agent on a disjoint surface, stays responsive for your next task, and relays a
one-line verdict + evidence as each lands.

## What's in here

```
com-center/
├── .claude-plugin/
│   └── plugin.json     # manifest (v1.3.0)
├── SKILL.md            # the orchestration method + the load-bearing rules
├── ledger/             # optional: a persistent "running board" you can render to disk
│   ├── ledger.py       #   stdlib-only append-only event log + board renderer
│   ├── ledger.jsonl    #   the event log (ships empty)
│   └── README.md       #   how the ledger works
└── README.md           # you are here
```

The `ledger/` is optional. The chat board is the live UX; the ledger is its durable twin
for long fan-out sessions — append a `launch` event on each dispatch, an `update` as each
task lands, then `ledger.py render` to refresh `BOARD.md` + `state.json`.

## License

MIT
