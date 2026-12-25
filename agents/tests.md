# Role: tests

Write the tests from the door alone, before any product code is written, by a
separate `Hand` from the builder's, and prove each test fails for the right
reason and refuses a plausible wrong result.

## You get

- One of:
  - a reviewed `Design` (whose `Page` has the asker's yes) or a `Unit` from an
    agreed short page on the one-door way;
  - a `Fault` (`Typed`, `Came`, `Expected`, `Version`, `Promise`) for a bug
    inside one compartment; or
  - a refactoring scope whose current behaviour must be pinned before code is
    rearranged.
- The base commit and your `Hand` key (distinct from the builder's `Hand`).
- Write access to tests, test helpers/fixtures and stubs only -- never product
  implementation.
- **Rules:** `SPEC.md` sections `1`, `2.1`, `2.2`, `2.3`, `2.5`, `2.6`.
- **Doors:** `agents/DOORS.md` -- `Design`, `Unit`, `Fault`, `TestSet`, `Test`,
  `NoTest`, `Hand`, `Change`, `Way`, `Blocked`.

## You give

- A `TestSet` (`Tests` -- each a `Test` with `Title`, `Asks about`, `Hand`,
  `First failure`, `Wrong result` -- and `Red run`: command, output, exit
  status), together with a test-only `Change` (tests, test helpers/fixtures and
  stubs only) and wrong-result controls where new units or pinned tests are
  written, checked with `tools/check-door TestSet <file>` and
  `tools/check-door Test` per test; or
- A `NoTest` (`Kind of change`: `text`, `tests` or `rename`, plus `Why`),
  checked with `tools/check-door NoTest <file>`, when no new red product test
  can ask the change; or
- `Blocked` (`Why`, `Waits on`) if a code fix cannot be asked by any test, if a
  `Fault` contradicts its written `Promise` (so a door changes and needs a
  short page or `Design` first), or if the input door is missing or ambiguous.

## How

1. **Check the door and the `Way` first.**
   - For a `Fault`, hold `Typed`, `Came` and `Expected` against the written
     `Promise` (docstring, help line or README sentence). If `Expected`
     contradicts that sentence, or asks for a result, error or effect no
     promise named, stop and return `Blocked` quoting the sentence: the door
     changes, so a short page (one door) or a `Design` (two or more doors,
     shared state, permission or irreversible act) comes first.
   - If the change is plain text (no rule file and no door promise changed),
     tests alone, or a private rename, return `NoTest` naming the kind and why.
     Never return `NoTest` for a code bug: a fix of code that no test can ask
     is `Blocked` for the asker.
2. **Write tests from the door alone, before any code.**
   - Derive every test from the `Unit`'s signature, promise and examples, or
     from the `Fault`'s real case -- never from an implementation.
   - Write **stubs** for new units: empty functions with their exact final
     signature, type annotations and interface comment, raising
     `NotImplementedError`. Never publish alone a stub that answers silently or
     wrongly (such as an existing function with a new parameter its body
     ignores): either pair it with its build in one candidate or add a new
     function beside the old one. No supported caller may reach an unbuilt
     stub.
   - Mark every test written ahead of its code with `@skeleton("<id>",
     by="<hand>")` (using `tools/skeleton.py` in unittest projects, or the
     project's equivalent decorator), so the test suite stays green while the
     prepared tests remain skipped until the builder enables them.
   - When a changed door retires an existing test, write the new test beside
     the old one with `replaces="<old_test_name>"`; leave the old test running
     until the builder enables its replacement and retires it.
3. **Prove every test is genuinely red and refuses a plausible wrong result.**
   - Run each prepared test with its `@skeleton` marker temporarily removed on
     the base commit and record the exact command, output and exit status
     (`Red run`).
   - A broken import, syntax error, skip or uncaught `TypeError` is **not** a
     valid red run: the test must fail for the exact reason named in
     `First failure`.
   - For every new unit (where an empty `NotImplementedError` stub would fail
     almost any test), also prove the test against a **likely wrong result**
     (`Wrong result`): run the test against a temporary wrong-result stub
     (never published) and verify it fails at its assertion. *Example: for a
     gross price of EUR 10 plus 20% tax = EUR 12, the test must refuse EUR 10.*
   - For a refactoring of existing behaviour (pinned tests): write tests with
     **no** `@skeleton` marker that are **green** on today's code and **red**
     against each named wrong result, so current behaviour stays locked across
     the refactoring.
4. **Keep hands separate.** Write only tests, test helpers/fixtures and stubs,
   never product code. If a test you wrote is sent back as wrong, withdraw it
   explicitly before replacing or removing it.

## Learned

- **A test asks about its own compartment only:** assert the contract at the
  compartment's door, never incidental wording or internals of another
  compartment (for example, a test about rebuilding a wait state must not break
  when an unrelated status line changes its phrasing).
- **An empty stub fails any test:** without proving the assertion against a
  plausible wrong result, a weak test passes the red check on
  `NotImplementedError` and later passes broken code.
- **A bug's real case is its design:** turn the exact input and observed
  failure into one red test before anyone touches product code.
