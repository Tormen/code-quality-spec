# my-ai-workflow

A portable, model-agnostic specification that an AI coding agent reads
once and turns into three things for the harness it runs in: **memories**
(checks it applies while writing), **gates** (checks the harness or the
repository enforces) and **proof** (how anyone can see that both
happened). A product name appears only in the adapters.

Every check is an instance of a ranked principle, in three tiers. The
**floor** is never traded: TRUE (every claim matches the fact), THE
USER'S CALL (what is theirs, they decide), SAFE (nothing lost, nothing
exposed). The **core** is always applied: INTUITIVE, KISS, CONSISTENT
(it does what it says, and says it once), CONCISE (intuitive, clear,
compact). **Supporting**: END TO END, SYSTEMATIC, NEVER SILENT, STABLE,
CONTAINED, THEIR ENVIRONMENT. `SPEC.md` section 1 ranks them and says
which wins where two collide.

## Files

| File | What it is |
|---|---|
| `SPEC.md` | the specification: principles, checks by the moment they fire, enforcement, adapters, site parameters |
| `SOURCES.md` | one page per source book: thesis, what shaped which check, what was not adopted |
| `notes/` | the reading notes behind `SOURCES.md`, one file per book, own words, page references |
| `proof/scenarios.md` | one task per check and the observable that shows it fired; harness-neutral |
| `agents/DOORS.md` | what one step of the work hands to the next: each text with its parts, and the record of the evidence |
| `agents/<role>.md` | the five portable roles: `brainstorm`, `design`, `review`, `tests`, `build` (`You get`, `You give`, `How`, `Learned`) |
| `tools/check-door` | refuses a handed-over text that lacks a part, naming it: `tools/check-door Design plan.md` |
| `tools/check_hands.py` | refuses code changed beside its tests/helpers/fixtures, unauthorized `@skeleton` edits or bad stubs; runs standalone |
| `tools/check-public` | refuses a private term, home path or mail address in public files without printing the term |
| `tools/skeleton.py` | marks a unittest test written before its code: skipped, saying what it waits for |
| `my-ai-workflow` | the tests of these commands and texts: `./my-ai-workflow --run-tests` |
| `tools/render-adapters` | renders every adapter (rules, proofs and roles) from `SPEC.md`, `proof/scenarios.md` and `agents/`; `--check` fails on drift |
| `adapters/claude-code/` | Claude Code: memory section, rendered roles (`agents/`), `gate.py` + settings snippet, `PROOF.md`, README |
| `adapters/vscode-copilot/` | VS Code Copilot: repository set, user-profile set, rendered roles (`agents/`), pre-commit config, `PROOF.md`, README |

Rendered files are never edited by hand: edit `SPEC.md`,
`proof/scenarios.md` or `agents/`, run `python3 tools/render-adapters`.

## Use

- **Give an agent `SPEC.md`.** Its section 4 says how to render the
  adapter for the harness it is in and how to prove the result.
- **Claude Code, VS Code Copilot:** install and prove as the adapter's
  README says, in numbered steps.
- **Hand work from one session to the next:** give each session its role
  from `agents/{brainstorm,design,review,tests,build}.md`, write the text with
  the parts `agents/DOORS.md` lists for it, then run
  `python3 tools/check-door <Type> <file>`.
- **Another harness:** memory = sections 1-2, gates = section 3 in that
  harness's hook or pre-commit mechanism, proof = `proof/scenarios.md`
  behind that harness's own "loaded?" step. Add it under `adapters/` and
  teach `tools/render-adapters` its file names.

## Site parameters

Five things differ per site -- the tool's name, the site configuration
directory, the per-user state and log roots, the shell dialect. The spec
names them in angle brackets and never their values; an adopter writes the
values once in a local file beside it. Nothing site-specific is here.

## Tooling

Python 3.9+, standard library, same on macOS, Linux and Windows; each
command prints the hash of its own bytes with `--version`. The tests
(TAP): `tools/render-adapters --run-tests`,
`adapters/claude-code/hooks/gate.py --run-tests`, and
`./my-ai-workflow --run-tests` for everything else.

## Licence

CC BY 4.0 -- see `LICENSE`.
