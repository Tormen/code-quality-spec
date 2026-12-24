## Principles, ranked -- every rule is an instance of one

<!-- rendered by tools/render-adapters from SPEC.md 7418998a8e01; do not edit here -- edit the spec and re-render -->

This section names what the checks below are instances of, so a case no
check covers is still decided right. There are three tiers. The FLOOR is
never traded. The CORE is always applied and outranks everything below it.
SUPPORTING comes last. Within a tier, the higher one wins a conflict. Each
*Test* is answered on the case at hand, and the arrow names the checks that
carry the detail.

**FLOOR -- never traded**

- **TRUE** -- every claim matches the fact. A name, a help text, a printed
  conclusion, a return value, an exit status and a document state what the
  behaviour does. A statement rests on something observed and shows it. A
  guess is marked as a guess. A thing is called absent only after someone
  looked for it. A fix is proven by a test that fails without it. A fact
  learned from an outside source is written into the project's README with
  its source and the time it was read, so it can be checked and aged.
  *Test:* which output shows it? -> comment, adversarial (see the spec, 2.4 "raw beside
  conclusion").
- **THE USER'S CALL** -- some things belong to the person the work is
  for: scope and direction, a name they will live with, anything that goes
  against their word, anything irreversible or outward-facing, money and
  permissions. They decide those. An order of theirs is no exception to
  critical questions: a reason against it is said at once, and they
  decide. Everything else the agent decides, says in one line, and keeps
  open to change. The user's words travel verbatim, and "can we ...?" is a
  question, not an order.
  *Test:* would their answer differ from the agent's in their own data,
  names or machines? If so, ask; if not, decide. (see the spec, 2.6 "WHEN talking to
  the user")
- **SAFE** -- nothing is lost and nothing is exposed. A removal can be
  undone. An install over an existing file merges instead of overwriting.
  A file is replaced through temp file + rename. What cannot be undone
  waits for `go`; what can be undone runs at once, and an exception holds
  only once the user names it. No secret goes on a command line. Only the
  user's explicit word, given after the risk was named, lifts this.
  *Test:* what is lost or exposed if it stops halfway? -> crash-safe,
  secret (see the spec, 2.4 "go").

**CORE -- ranked, always applied**

1. **INTUITIVE** -- everything we produce (a tool, an application, a script,
   a website, ...) is intuitive to use: right the first time for someone
   who never saw it, its source or the conversation. The word people type,
   a default that does the everyday thing, the concrete thing named instead
   of a label. It comes from 2 and 3 (systematic leads to logical, logical
   to intuitive), never from taste.
   *Test:* would a stranger get it right without asking? -> plain call,
   name (see the spec, 2.4 "adaptive").
2. **KISS** -- one rule covers every case. Complexity grows one reasonable
   exception at a time, so an exception, a second mechanism or a
   compatibility path means the rule is wrong. Fix the rule where it lives.
   Prefer the simplest thing that works and deep units (a small interface
   over real work) to many shallow ones. Define errors out of existence
   before handling them. Let the cheapest thing that can decide do the
   deciding.
   *Test:* is there an "except when" that one more general rule would
   remove? -> deep, general vs special, errors out.
3. **CONSISTENT** -- it DOES what it SAYS. A name, help text, conclusion,
   return value, document and behaviour are ONE claim made in several
   places, and quality is the absence of any gap between them. The claim
   has two faces. *Agreement*: every place states the same thing.
   *Uniqueness*: no decision is stated twice, because two copies drift. A
   new piece copies the shape of its nearest analogue.
   *Test:* taken literally and alone, would the reader be right? Is the
   analogue named? Is the fact already stated somewhere that could be
   asked instead? -> analogue, one owner.
4. **CONCISE** -- three tests, applied in this order and always written
   with their parentheses: **intuitive** (right at first reading, with no
   decoding and nothing to look up), **clear** (only one reading, however
   closely one looks) and **compact** (nothing the reader does not need: no
   repeat, no zero count, no history). It applies to every text: output,
   help, README, comments, commit messages, designs and the agent's own
   replies. Intuitive and clear fail in opposite directions. A legal text
   is clear and not intuitive. A flag called `--eject` over a setting that
   only unmounts is intuitive and not clear.
   *Test:* is there only one reading? Would anyone miss the line? (see
   "WHEN documenting" in 2.6)

**SUPPORTING -- ranked**

5. **END TO END** -- whoever starts a thing finishes it, and a machine does
   what a machine can. Work is committed and published. Documentation
   changes in the same edit. A tool sets itself up and cleans up after
   itself. The user is never the courier. An open item waits on someone;
   one that waits on nobody is started now, not listed: nothing wakes
   anyone to do it later.
   *Test:* what is left for someone else? Whom does each open item wait
   on? -> scoped, dependency.
6. **SYSTEMATIC** -- a finding is fixed once, everywhere, in the rule that
   allowed it, where that rule lives: never broader and never narrower. A
   correction given once holds from then on.
   *Test:* can it come back elsewhere or later?
7. **NEVER SILENT** -- whatever was done, decided, skipped or failed is
   said where the reader looks, in one line with its reason, and an open
   item with whom it waits on. State that must outlive the conversation
   goes in a file, not in the chat.
   *Test:* could it happen and nobody see it? Whom does it wait on? (see "names its reason" in
   2.4)
8. **STABLE** -- a second run changes nothing. An interrupt, a sleep, a
   power cut or a lost network leaves a state the next run takes up. A rule
   that the system's own defaults contradict does not enforce, it churns:
   move the default or move the rule, never add an exclusion list.
   *Test:* run it twice; kill it midway and run it again. -> second run,
   crash-safe.
9. **CONTAINED** -- a secret, a grant, a fix, a commit and a private fact
   reach exactly as far as they must. The fix goes into the one tool that
   broke, never into a default for everyone. Code stays generic, and site
   values come from local configuration.
   *Test:* what does it now reach that did not need it? -> secret, scoped,
   the site parameters.
10. **THEIR ENVIRONMENT** -- written for, and tested in, the place it runs:
    that platform's userland, the `<shebang dialect>` and the user's own
    `PATH`. "You can now run X" is proven by running X as the user types it:
    the installed copy their shell finds, never the source.
    *Test:* did it run there, as the user types it? (see the spec, 2.6 "WHEN running
    commands")

**Where two collide**

- CONCISE never beats INTUITIVE or CONSISTENT. A line cut until it needs
  decoding is not concise; when it is unclear, change the words, not the
  length.
- INTUITIVE beats a convention: the word people reach for is accepted
  beside the regular one.
- THE USER'S CALL covers only what is theirs. Asking about the rest is
  micro-management, not care.
- SAFE gives way only to THE USER'S CALL, given explicitly and after the
  risk was named.
- CONTAINED beats the quick global switch: fix the one tool, never a
  default for everyone.
- TRUE and NEVER SILENT stay cheap: a token beside the conclusion and one
  line per action, never a second run to get them.

## CODE DESIGN: the checks, by the moment they fire

<!-- rendered by tools/render-adapters from SPEC.md 7418998a8e01; do not edit here -- edit the spec and re-render -->

### BEFORE writing a unit (a function, class, module, verb or flag)

- **analogue** -- the nearest existing thing in the tool (same read/write
  character, same scope, same destructiveness) is found, its shape copied,
  and named. When the analogue contradicts what taste proposed, the
  analogue wins, and the reply says so. A house rule beats the analogue:
  an undoable change runs at once even where the nearest verb guards one
  with `go` (the user, 2026-11-24: "this is easily / cheaply revertable
  and we said all that is revertable does not need the go"). Consistency
  is derived from the tool, never from preference. A convention is changed
  only with new information and by converting every old use in the same
  change -- never left beside the old.
  *Test:* the analogue is named.
- **deep** -- the body does real work behind a short signature. A unit that
  only forwards its arguments to a near-identical signature, or two units
  that can only be read together, is ONE unit: merge. A getter/setter pair
  that exposes a field, or a method that hands out an internal collection,
  is a shallow unit: expose the behaviour instead. Write the unit's
  interface comment before its body; a comment that cannot be short says
  the abstraction is wrong.
  *Test:* the body is clearly more than its signature and comment.
- **one owner** -- a format, path, constant, protocol detail or order of
  steps known to two places has ONE owner that the others ask. Code is split
  by what it KNOWS, not by when it runs: read / parse / write as three
  functions that all know the file format is one decision spread over three.
  A dependency on one program the user may replace (a terminal, say: its
  detection, its escape codes, its paste behaviour) lives in ONE unit per
  tool, which the rest asks by capability, so a switch touches that unit only.
  *Test:* grep the literal; a hit outside its owner is a leak.
- **plain call** -- the everyday call carries no flag and no rarely used
  parameter; defaults cover it.
  *Test:* write the everyday call -- does it name anything it does not use?
- **general vs special** -- a shared helper knows nothing of any one
  caller; the special case sits in the caller, at the top. A special-case
  `if` inside a general helper is the KISS exception-smell in code. An `if`
  stays in a shared unit only when a domain expert would state the rule as
  an if; a branch on a type, a flag, a null or an environment name is
  accidental and becomes its own unit or a dispatch.
  *Test:* a second, different caller could reuse the helper unchanged.
- **twice** -- for anything that outlives the change (a configuration key,
  a command-line verb, a function others call) a second, genuinely
  different shape is sketched, and one line says why the chosen one wins.
  *Test:* the alternative is named in the design or the reply.
- **dependency** -- standard library first; a third-party dependency is
  added only when it earns its place, and the tool then sets up its own
  environment on first use rather than asking anyone to install anything.
  *Test:* the dependency's one-line "why" is written where it is declared.

### WHILE writing the lines

- **errors out** -- the operation is first defined so the edge case is
  simply covered (`mkdir -p`; removing what is already gone is done). A
  guard that every caller would repeat moves INTO the unit. What still
  reaches the caller is something the caller can act on, reported through
  the tool's one error call with its code (see the spec, 2.4 "failure"). What
  cannot be defined away is handled as low as the handling is useful and
  aggregated as high as possible -- one handler for a class of failures,
  not one per call; what nobody can act on crashes.
  *Test:* no guard repeated at two call sites.
- **name** -- the name of anything (a variable, a configuration key, a
  flag, a verb, a function, a file, a task, a design) is intuitive and has
  one reading; too long beats too short (the user, 2026-12-24: "naming of
  anything: Must be INTUITIVE and I prefer too VERBOSE than too short and
  cryptic or 'mehrdeutig' like NEVER !"). It names what the thing holds or
  does, never only a word about it: a key `NEVER` holding the file-name
  patterns that are never sent reads as a switch; `FILE_SOURCES_BLACKLIST`
  says what it holds. One concept, one term, across the whole tool. A name
  that is hard to find means the unit does not do one clear thing: fix the
  split, not the name. One NAME is one MEANING: every consumer of a
  variable or flag is read before two uses of it are called the same.
  *Test:* a reader who sees ONLY the name guesses right what it holds or
  does.
- **comment** -- says what the code cannot: the interface comment says WHAT
  and WHY for the caller, never HOW; an inline comment gives the non-obvious
  why; a comment that repeats the code is deleted; a comment that must be
  long to be complete says the unit is too complex. Every comment, help
  line, config comment and README sentence is a CLAIM about behaviour (one
  that cannot be kept true is not written): re-read in the SAME edit that
  changes the behaviour, and run by the test suite when it is a command.
  Design rationale lives next to the code it explains, once; other places
  point at it; a commit message may carry a copy but is never its only home.
  *Test:* delete the comment -- is anything lost that the code does not say?
- **boundary** -- external input (arguments, configuration, files, the
  network, another tool's output) is checked ONCE, where it enters; inside,
  invariants are asserted and a violation stops the run loudly -- a program
  that dies early tells no lies. Only REAL constraints reject: a bound that
  protects nothing is widened. A value handed to a parser (a regex, a
  keypath, a glob, a shell word, SQL) is read as structure wherever it holds
  that parser's metacharacters, and answers plausibly: use its escape hatch
  (`grep -e`, `--`, a parameter binding), and test with a value holding one.
  *Test:* no value validated at two depths; every rejection names what
  would break.
- **crash-safe** -- a file is written as temp file + rename; a lock is an
  atomic `mkdir`; whatever state an interrupt leaves is one the next run
  takes up.
  *Test:* kill it mid-write and run it again: nothing lost, nothing doubled.
- **secret** -- a password, token or key never appears as a literal
  argument on a command line (shell history, process lists and synced
  dotfiles all record it): a prompt, standard input, a file, or a secret
  manager instead. A credential is stored only where every reader already
  had the capability it grants.
  *Test:* no secret literal in any command the tool runs or prints.

### BEFORE committing

- **one kind** -- a commit is a refactoring (every test passes unchanged) OR
  a behaviour change (with its new test), never both; its message says
  which. Mixing them makes a regression impossible to locate.
  *Test:* the commit message names one of the two, and the diff is only that.
- **pinned** -- code that had no test got a characterisation test FIRST,
  one that records what it does NOW, right or wrong, through a seam (a
  parameter, a function boundary, a configuration key) that needed no edit
  to the logic.
  *Test:* a test touching the changed lines existed BEFORE the change.
- **adversarial** -- the test written for a fix is the input that makes the
  code answer confidently and wrongly, not the input that confirms it
  works; and after it passes, the fix is neutered in a copy and the test
  must fail against it. A test that passes before the fix certifies the
  bug.
  **Every bug and every problem gets one, ALWAYS, from the REAL case** (the
  user, 2026-11-26: "please ensure that ALL bugs and problems ALWAYS get a
  real-world regression test !"): the command the user typed, the config
  and the output they pasted, as they happened -- never an input made up to
  pass. The task filed for it names that case as its test (`Test: mytool
  start web starts the web service -- no ERROR 011`), so the builder starts
  from it and the case never comes back unseen.
  *Test:* the test fails on the neutered copy.
- **tested at the right size** -- while working, only the tests the change
  touches are run (`--run-tests <filter>`: seconds, not minutes); the FULL
  suite runs once before the code is USED -- at install, deployment or
  release -- and never on every small edit, nor before a commit. When the
  install or deployment path runs the full suite itself as its gate, that
  run IS the one: nobody runs it ahead of it. A commit rests on the
  filtered run and says so. A full run goes in the background like any
  long command.
  *Test:* the install, deployment or release path refuses without a full
  green run; no change triggered the full suite more than once.
- **second run** -- a tool that enforces or installs state is run twice
  before the commit.
  *Test:* the second run changes nothing and prints nothing to change.
- **clearer** -- the code the change TOUCHED is no harder to read than
  before; the tidying it prompted is a commit of its own (see "one kind").
  *Test:* read the touched lines as a stranger -- easier than before, or at
  least not harder.
- **scoped** -- a commit contains only the project it is about, and work is
  committed and pushed at each finished unit, never banked up. Unpublished
  work is invisible to every other machine and every other session, and
  drifts.
  *Test:* `git status` of the project is clean and not ahead when the task
  is called done.

### Python

Static typing is enforced by the type checker in strict mode (layer 3), and
the mechanical style checks are a linter's job, not a memory's. Four
checks need judgement:

- **unrepresentable** -- a value from a fixed set is a `Literal` or an
  `Enum`, never a bare `str`; two kinds of id that must not mix are a
  `NewType` each; constants are `Final`; `X | None` only where None is a
  real answer; a class with an invariant enforces it in `__post_init__`, so
  no broken instance can exist.
  *Test:* no `str`/`int` parameter whose valid values are a known set.
- **shaped** -- a record passed between functions is a dataclass
  (`frozen=True` unless it must change); more than two return values are
  one object, not a tuple; `TypedDict` only for a dict that crosses a
  boundary as JSON.
  *Test:* no `dict[str, Any]` and no 3-tuple crossing an internal boundary.
- **parsed once** -- arguments, configuration, JSON and other tools' output
  become typed objects at the boundary -- parsed, not merely validated, so
  the type carries the proof; inside, `isinstance` on the tool's own data
  is a smell. ("boundary", in Python.)
  *Test:* `isinstance` appears only in parsing code.
- **composed** -- inheritance only for a behavioural contract the subclass
  keeps (invariants held, preconditions not strengthened, postconditions
  not weakened); a structural need is a `Protocol`; mixins only, otherwise
  single inheritance; never a subclass of a built-in. A class exists only
  when there is state with an invariant to guard -- otherwise functions in
  a module.
  *Test:* every new subclass "behaves as" its parent; every new class
  guards an invariant.

A failure is raised as the tool's one root exception carrying its code
(see the spec, 2.4 "failure"), chained with `raise ... from e`; `except Exception` exists
at the top of `main` (where it becomes the one-line ERROR and the trace
file) and where a foreign library's failures are turned into that root
exception, nowhere else. A tool with third-party dependencies creates its
own virtual environment on first run and re-executes itself inside it,
saying so in one line.
