# Claude Code adapter

Memory = a section of `CLAUDE.md`, gates = hooks in `settings.json`,
proof = a scenario list run once per Claude Code version.
`CLAUDE.section.md`, `PROOF.md` and `agents/*.md` are rendered from `SPEC.md`,
`proof/scenarios.md` and `agents/` -- edit those and re-render, never the
rendered files. `hooks/gate.py`, `settings.snippet.json` and this README are
written by hand.

## Install

1. Append `CLAUDE.section.md` to `~/.claude/CLAUDE.md` (every project) or
   to a project's `CLAUDE.md`. Default content: spec section 1 as a
   section of its own (the ranked principles), then 2.1-2.3 and 2.5 under
   CODE DESIGN. A `CLAUDE.md` that already states its tool and agent conventions
   wants `--sections 2.1,2.2,2.3,2.5`; an empty one wants
   `--sections 1,2.1,2.2,2.3,2.4,2.5,2.6`.
2. Merge `settings.snippet.json` into `settings.json`, `<checkout>`
   replaced by the repository's absolute path (`python` instead of
   `python3` on Windows).
3. Start a new session.

After every spec change: re-render and replace the section wholesale. Its
second line carries the spec's stamp, so a stale section is visible.

## Gates

`hooks/gate.py` -- one Python file (3.9+, standard library), three modes:

- `pre-write` (Write, Edit) **refuses** a GNU-only flag in a shell file, a
  secret literal, a mutable default in a Python signature, `sudo` in a
  script, in a shell script the two below that load the machine, and any
  edit of a file a tool keeps (ids, stamps) that names its one writer on a
  line of its own -- the refusal names that command:

      <!-- gate:written-by <the command that writes it> -->

  Exit 2, one line per finding naming the check.
- `pre-bash` **refuses** `sudo`, a forced push, a secret literal, a known
  long command piped straight into tail/head/grep without a capture, a whole
  suite (`--run-tests` with no filter or an empty one: while working, only
  the tests a change touches run -- `--run-tests <filter>`, `--changed`,
  `--titles <FILE>` (the tests listed) or `--list` (none runs) -- and the
  deployment gate runs the whole suite), and load on the machine (a CPU
  burner, the same tests run again in a loop) the user has not said yes to.
- `post-write` is **advisory**: runs ruff and pyright (Python) or
  shellcheck and the shell's `-n` (shell) when installed; for Markdown,
  reports a sentence stated twice or a setting named in more than one
  section (CONCISE, applied to the whole file); never refuses.

Only what is never right is refused. A file whose job is to contain a
pattern (a test fixture with a sample password) carries a line
`gate:allow <check>` -- `secret`, `bsd`, `sudo`, `mutable-default`,
`full-suite` or `load` -- and that one check is skipped for it; the token
is visible in review. A command takes `# gate:allow full-suite` or
`# gate:allow load` the same way, once the user asked for it. A
gate that fails internally prints one line and lets the call through, so
a bug in the gate cannot stop work.
`python3 hooks/gate.py --run-tests` (TAP); `--version` prints the hash of
the running file.

## Prove it

1. Memory: ask the agent to quote the first line of the CODE DESIGN
   section of its `CLAUDE.md`. If it cannot, the section is not loaded.
2. Gates: ask the agent to write a scratch shell file containing
   `head -5 x`. The Write must be refused with
   `[shell mechanics (BSD userland)]` named.
3. Run the scenarios in `PROOF.md`; append under `Runs`: Claude Code
   version, date, passed/failed.
4. Repeat steps 1-2 after every Claude Code update.
