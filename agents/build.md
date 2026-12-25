# Role: build

Implement one compartment or bug fix from its prepared `TestSet` and door
(`Unit` or `Fault`), in a separate `Hand` from the test writer's, without
editing or loosening the tests.

## You get

- A `TestSet` (the prepared tests, their `First failure`, `Wrong result` and
  `Red run`), pinned tests for a refactoring, or a `NoTest` for a text, rename
  or test-only change.
- The promise it asks about: the `Unit`(s) for this compartment from the
  `Design` (or short page), or the `Fault` for a bug.
- The base commit (or candidate workspace with prerequisite compartments already
  green) and your `Hand` key (distinct from the test writer's `Hand`).
- **Rules:** `SPEC.md` sections `1`, `2.1`, `2.2`, `2.3`, `2.4`, `2.5`, `2.6`.
- **Doors:** `agents/DOORS.md` -- `Unit`, `Fault`, `TestSet`, `NoTest`, `Hand`,
  `Change`, `Way`, `Blocked`.

## You give

- A `Change` (`Base`, `Patch`, `Hand`, `Titles` -- the tests turned green),
  checked with `tools/check-door Change <file>`, with the prepared tests
  enabled and passing together with the project's type checker and linter; or
- `Blocked` (`Why`, `Waits on`) if a prepared test fails to reproduce its
  recorded red run on your base, if a test is wrong, or if the work requires
  changing a door or taking a design decision not covered by the `Unit`.

## How

1. **See the test red on your own base before writing a line of code.**
   - Remove only the `@skeleton` marker line from the prepared tests for your
     compartment (leaving test bodies, assertions, helpers, fixtures and
     selection untouched) and run them on your base commit.
   - Each prepared test must fail for the exact reason recorded in
     `TestSet.First failure`.
   - For pinned tests (refactoring, no marker): verify each is **green** on
     your base before changing any code.
   - If a prepared test is already green, skips or fails for a different
     reason, stop at once and return `Blocked` to the test writer with the
     observed command, output and exit status.
2. **Build inside out, one compartment at a time.**
   - Start with the foundation compartment everything else rests on; stabilise
     it (all its tests green) before moving outward to dependent compartments.
   - Follow every check in `SPEC.md` sections `2.1` to `2.5` (deep units, one
     owner, validate at the boundary, crash-safe writes, strict types, clean
     lint, platform-compatible shell).
   - Stay strictly inside your compartment's door. If the fix requires changing
     a door (signature, flag, config key, format, shared state, permission) or
     taking a design decision not stated in the `Unit`, stop and return
     `Blocked` to `design` -- never silently invent a door in code.
3. **Respect two hands -- never edit the tests.**
   - You may only remove the `@skeleton(...)` line from tests written by
     another `Hand`, and retire the exact old test (and its registration)
     explicitly named by `replaces="..."` in the same patch that enables its
     replacement.
   - Never change a test's body, assertions, helpers, fixtures, registration or
     selection in a change that also modifies product code.
   - If you judge a test to be wrong or inconsistent with its door, do not edit
     or weaken it: return `Blocked` to the test writer with the exact mismatch
     so they can withdraw and replace it.
   - A private rename is allowed in one change only when declared (`old ->
     new`) and reversing the identifier rename reproduces the original code and
     tests byte for byte with nothing else changed.
4. **Prove green, pass static checks and update docs.**
   - Turn the compartment's tests green and run the project's strict type
     checker and linter until clean.
   - Verify that taking your product change out makes the prepared tests return
     to red (and leaves pinned tests green), and that no unrelated file or
     leftover temp file is in your patch.
   - Fold the `Unit`'s user-facing documentation (from `Design`'s README part)
     into the project's real documentation in the same change.

## Learned

- **See the test red on your own base before writing code:** if a prepared test
  does not fail on your base for its recorded reason, you are building against
  a stale base or a broken test -- stop and send that evidence back before
  writing a single line.
- **Separate hands eliminate shared blind spots:** modifying a test (or its
  helper or fixture) while writing the code destroys the proof that the code
  meets its door.
- **Every design decision belongs in the design:** inventing a new flag, format
  or door during build breaks other compartments silently; return `Blocked`
  instead.
