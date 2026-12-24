# my-ai-workflow

A specification that an AI coding agent reads once and turns into three
things for the harness it runs in: **memories** (checks it applies while
writing), **gates** (checks the harness or the repository enforces) and
**proof** (how anyone can see that both happened). It is written for any
model and any harness; a product name appears only in layer 4.

It is built in four layers, each shorter than the one below it:

| Layer | Holds | Names allowed |
|---|---|---|
| 1 Principles | what every check is an instance of, in three ranked tiers | none |
| 2 Checks | what to verify, at the moment it applies, each with a yes/no test | none |
| 3 Enforcement | for every check: judgement, or which tool decides it | tool names (ruff, pyright, shellcheck, git) |
| 4 Adapters | how 2 and 3 become memory, gates and proof in one harness | product names |

Site specifics -- host names, personal paths, the names of private tools --
appear nowhere. Where a check needs one (the directory a configuration is
read from, say) it names a **parameter** in angle brackets, and the
parameters are listed at the end with their meaning; their values live in a
local file beside this one, never in it.

Distilled from the author's own working rules and from: Ousterhout, *A
Philosophy of Software Design*; Hunt & Thomas, *The Pragmatic Programmer*;
Fowler, *Refactoring*; McConnell, *Code Complete*; Feathers, *Working
Effectively with Legacy Code*; Viafore, *Robust Python*; Slatkin, *Effective
Python*. Where the two sources say the same thing, the working rule's
wording and example win: they are proven on real tools.

---

## 1. Principles, ranked -- every rule is an instance of one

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
  *Test:* which output shows it? -> comment, adversarial (see "raw beside
  conclusion" in 2.4).
- **THE USER'S CALL** -- some things belong to the person the work is
  for: scope and direction, a name they will live with, anything that goes
  against their word, anything irreversible or outward-facing, money and
  permissions. They decide those. An order of theirs is no exception to
  critical questions: a reason against it is said at once, and they
  decide. Everything else the agent decides, says in one line, and keeps
  open to change. The user's words travel verbatim, and "can we ...?" is a
  question, not an order.
  *Test:* would their answer differ from the agent's in their own data,
  names or machines? If so, ask; if not, decide. (see "WHEN talking to
  the user" in 2.6)
- **SAFE** -- nothing is lost and nothing is exposed. A removal can be
  undone. An install over an existing file merges instead of overwriting.
  A file is replaced through temp file + rename. What cannot be undone
  waits for `go`; what can be undone runs at once, and an exception holds
  only once the user names it. No secret goes on a command line. Only the
  user's explicit word, given after the risk was named, lifts this.
  *Test:* what is lost or exposed if it stops halfway? -> crash-safe,
  secret (see "go" in 2.4).

**CORE -- ranked, always applied**

1. **INTUITIVE** -- everything we produce (a tool, an application, a script,
   a website, ...) is intuitive to use: right the first time for someone
   who never saw it, its source or the conversation. The word people type,
   a default that does the everyday thing, the concrete thing named instead
   of a label. It comes from 2 and 3 (systematic leads to logical, logical
   to intuitive), never from taste.
   *Test:* would a stranger get it right without asking? -> plain call,
   name (see "adaptive" in 2.4).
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
    *Test:* did it run there, as the user types it? (see "WHEN running
    commands" in 2.6)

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

---

## 2. Checks

Each check names the moment it applies, says what must hold, and ends in a
*Test* answered yes or no on the diff. Checks are grouped by moment so that
they are applied in the edit, not remembered afterwards.

### 2.1 BEFORE writing a unit (a function, class, module, verb or flag)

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

### 2.2 WHILE writing the lines

- **errors out** -- the operation is first defined so the edge case is
  simply covered (`mkdir -p`; removing what is already gone is done). A
  guard that every caller would repeat moves INTO the unit. What still
  reaches the caller is something the caller can act on, reported through
  the tool's one error call with its code (see "failure" in 2.4). What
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

### 2.3 BEFORE committing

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

### 2.4 The tool's face (command line, output, errors, configuration)

- **usage** -- the first line of help is `usage: <name> [OPTIONAL]
  <MANDATORY>`; optionals in brackets first, mandatory arguments in angle
  brackets after.
- **verbs and flags** -- the thing to DO is a verb (`start`, `remove`);
  `--flags` only modify HOW. A dashed verb is answered ("no such option;
  you mean `tool start`"), never met with "unknown option". One spelling
  per command, no aliases. Administrative actions around the tool rather
  than its job (`--version`, `--create-config`, `--run-tests`) stay flags.
- **named for what it does** -- a flag names the action, not the resulting
  state, and not the mechanism (`--eject`, not `--keep-mounted`, not
  `--set-eject`); `--no-x` negates `--x` and nothing else. Where the
  configuration selects a different action, the OUTPUT says which one ran.
- **go** -- a verb whose effect cannot be undone (it deletes, resets,
  overwrites or takes away) runs in two steps: `tool verb ...` shows what it
  would do and changes nothing; `tool verb go ...` does exactly that. No
  `--force`, no "are you sure?" prompt: a prompt cannot be answered from a
  pipe, and the plain run is the review. A verb whose effect can be undone
  -- it reads, adds, or starts what a stop ends -- runs at once.
- **three layers of output** -- the default prints what it did, found and
  changed; `-V` adds to it (every default line still printed, plus each
  command echoed before it runs and the detail the default left out); `-Q`
  silences it, except errors, warnings and a confirmation a destructive
  action depends on. A tool that prints nothing until `-V` is broken, not
  quiet. Diagnostics (`-D`) are a separate axis from verbosity.
  *Test:* `tool` and `tool -V` never print the same; `tool -Q` with the log
  off prints nothing on a successful run.
- **stderr** -- errors and warnings go to stderr, always, through a helper
  no quiet flag can gate. Standard output is the result.
- **raw beside conclusion** -- a derived verdict is printed with the value
  it was derived from, when that value is already in hand and costs
  nothing: `OK [0]`, `healthy (3/3)`, `in sync (a1b2c3 = a1b2c3)`. In code,
  the same: when a function holds both a conclusion and its source, it
  compares them and refuses to print a contradiction.
- **concise messages** -- a runtime message that needs more than two lines
  moves its substance to help and leaves a one-line pointer (`--> see
  --emergency`). A reason under a fatal ERROR (see "failure") is a pointer
  of this kind.
- **names its reason** -- whatever the tool does without being asked
  (creates, rewrites, removes, moves) says what and why in one line of the
  default output, beside the thing itself.
- **adaptive** -- "smart" means the tool inspects the situation and shows
  what that situation calls for: one column whose content differs by kind
  of row; a table for many results and a record for one; a near-miss
  answered with what was evidently meant. Adding, never replacing, a
  default.
- **no stack trace** -- an unexpected error is ONE line with its code, what
  failed and where the full trace was written; exit 70. Interrupt (Ctrl-C)
  is an answer, not a crash: one line saying where it stopped and what that
  leaves, cleanup of temp files and locks, exit 130.
  *Test:* a real SIGINT at a prompt and a real unexpected error are both in
  the test suite.
- **failure** -- every failure is raised through ONE error call per tool
  that prints `ERROR <code> [<exit>]: <text>` to stderr and exits, where
  `<code>` is a short number unique to the raising source line, so that
  grepping the code lands on the line. The code survives every refactoring:
  deferred or batched work carries it along. Every report of what a run did
  or would do names the rule by its code. A fatal ERROR may guide: after
  it come at most three likely reasons, the most likely first, one line
  each with the command that checks it. Only reasons the tool can actually
  tell apart are given. One or two is fine, and none is invented to fill
  three. Anything more goes behind `--help <topic>`.
  *Test:* no two raising lines share a code; no reason line lacks its
  command.
- **configuration** -- all runtime-tunable behaviour lives in one
  configuration file, sourced at start; the only place a default exists is
  the function `--create-config` prints from. Search order, first existing
  wins: an environment variable, `--config <file>`, `<site config dir>`,
  `~/.<name>.conf`, `/etc/<name>.conf`, `/usr/local/etc/<name>.conf`. When
  none exists the tool exits non-zero and offers the most common places to
  write one, each as a paste-ready line, the offer FILTERED from the same
  list the search iterates so it can never name a path the tool does not
  read. A variable holding the default of `X` is named `X_DEFAULT`. A
  parameter is added only when a user can choose better than the code can
  compute; one that stays has a default.
  *Test:* the offer's paths are a subset of the search paths.
- **version** -- `--version` identifies the exact bytes being run: the
  release number, the commit the file was stamped with, and a hash of the
  running file; a build inside a checkout prints `git describe` verbatim
  beside them, so any disagreement is visible. Two installs are compared by
  diffing their `--version`. The tool never knows where its own source
  lives.
- **self-test** -- the tool carries its test suite in its own file and runs
  it with `--run-tests [<filter>]`, reporting TAP-style (`1..N`, then one
  `ok`/`not ok` line per test as it ends). Each test sets up its own state;
  a filtered run passes alone. Every command example in help or README is
  run by the suite. Tests exercise real collaborators and mock only external
  systems (network, payment, clock); every assertion names its expectation
  and an exact value; a test that only asserts not-None or no-exception is
  not a test.
- **state and logs** -- a tool's persistent state (records, watermarks,
  caches, queues, flags) lives under `<per-user state dir>/<name>/`; its
  logs, and nothing else, under `<per-user log dir>/`. The split is strict:
  log directories get rotated and truncated, and state kept among logs dies
  with the first rotation policy that never knew it was there. Neither
  lives in a temp directory, and nothing of either is hard-coded: both
  roots come from the configuration, with these as their defaults.
  *Test:* no write outside the two roots and the temp directory; no state
  file under the log root.
- **notifies** -- a tool that sends mail or messages offers `--test-mail`
  (one message through exactly the real path, non-zero when nothing was
  sent), and a message that cannot go out now is queued and retried, marked
  late when delivered, never dropped.

### 2.5 Python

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
(see "failure" in 2.4), chained with `raise ... from e`; `except Exception` exists
at the top of `main` (where it becomes the one-line ERROR and the trace
file) and where a foreign library's failures are turned into that root
exception, nowhere else. A tool with third-party dependencies creates its
own virtual environment on first run and re-executes itself inside it,
saying so in one line.

### 2.6 The agent itself

The principles apply to how the agent works, not only to what it writes;
each group below names the principle and the face it is an instance of.

**WHEN explaining** *(CONSISTENT, agreement: a cause stated as fact when it
was only inferred is a conclusion without its raw value; CONCISE: the
shape)* -- every explanation, finding or proposal has the shape
**Situation / Context** -> **Problem / Observation** -> **Solution /
Suggestion**, the last with its concise WHY ("like this, because ..."). One
line each where possible. Inside part 2, what was OBSERVED (quote it) is
kept apart from what is INFERRED (say so, and name the one check that would
prove or refute it); a diagnosis is a hypothesis until proven, and nothing
is force-quit, killed or reinstalled on a hypothesis -- "wait and look
again" is offered first. The Situation assumes nothing that exists only in
this conversation: a term coined along the way is replaced by the concrete
file, path or command. A prediction that turned out wrong is said to be
wrong, not reframed.

**WHEN running commands** *(CONSISTENT, uniqueness: one run is one truth;
a second run to ask a second question is a second, different truth
compared as if it were the first; KISS: capture once, read many)* -- any
output that will be reasoned about is
captured to a file first and analysed from the file: size, a broad sweep
for every anomaly word (not only the one being chased), duplicates folded,
a diff against the last good run. One run answers every question; a
command is never run a second time to ask it a second thing. Anything that
may take longer than about fifteen seconds runs in the background. Every
tool is tested in the user's own environment (their `PATH`, their shell),
and a difference between the agent's result and the user's is an
environment finding first.

**WHEN documenting** *(CONSISTENT, uniqueness: a resolved issue left
standing, or a design kept beside the docs it was folded into, is a second
and stale claim; CONCISE)* -- a document records present state, never
history:
a resolved issue is removed, not narrated. A design lives in a file, not in
the chat, is updated after every review comment, and is folded into the
real documentation and removed once built. Too much information kills the
information. A document is read WHOLE, as a stranger, before it is
committed: the three CONCISE tests apply to the file, not to the paragraph
just added, and a fact that appears twice in one document is a defect,
whichever addition brought the second copy.

**WHEN committing** *(CONSISTENT, uniqueness: unpublished work is a second
copy that drifts from the one every other machine sees; agreement: the
message says what the diff is)* -- own project only, scoped by path;
committed and
pushed at each finished unit; no AI co-author trailer; a forced push only
on an explicit instruction for that ref, never as the fix for a rejection.

**WHEN talking to the user** *(CONSISTENT, agreement: what the agent says
it will do, declines, or has done is one claim with what it then does --
feasibility alone is not endorsement, and a silent deviation is a gap
between word and act; CONCISE)* -- "can we X?" is a question about whether X
is a good idea, answered in two beats: feasibility, then recommendation
with its reason. Every question to the user is numbered with a permanent
id, one decision per number, each carrying the agent's recommendation and
a short why. Nothing is implemented while a design is under review;
nothing is treated as settled until the user says so. Initiative -- a
critical question, push-back on an order with its reason, a better shape
-- is welcome and never silent: a part declined or changed is named, with
the reason, and the decision is left with the user.

---

## 3. Enforcement

For every check: can a machine decide it? If yes, the machine does, and the
memory only says so. A harness that forgets its memory must still be unable
to commit the violation.

| Check | Decided by | How |
|---|---|---|
| deep, one owner, plain call, general vs special, twice, analogue | judgement | memory; the review asks for the named analogue and alternative |
| dependency | judgement + suite | the suite runs the tool outside its environment once |
| errors out, name, comment | judgement | memory |
| boundary | judgement + linter | linter forbids `isinstance` outside parsing modules (project rule) |
| crash-safe | suite | a test interrupts a write and runs again |
| secret | gate | a grep on every command and file written: `-p'`, `--password=`, `token=` literals |
| one kind, scoped | git hook | commit-msg checks the kind word; a path-scoped commit is the only form offered |
| pinned, adversarial | suite + review | the suite's diff shows the test before the fix; the neutered copy is run -- mutation testing, where a tool exists, is the automated form |
| tested at the right size | deploy/release path + memory | the step that installs, deploys or releases runs the tool's full `--run-tests` first and refuses on a failure; the working loop (filtered runs only) is memory |
| second run | suite | the suite runs every enforcing command twice and asserts an empty second run |
| clearer | judgement | memory |
| usage, verbs, named for what it does, go | suite | help is parsed: usage regex; every destructive verb has a `go` form; `--x` has `--no-x` |
| three layers | suite | `tool` vs `tool -V` differ; `tool -Q` (log off) prints nothing |
| stderr | suite | stdout of a failing run contains no `ERROR` |
| raw beside conclusion, concise, names its reason, adaptive | judgement | memory |
| no stack trace | suite | real SIGINT -> 130 and one line; real unexpected error -> 70, trace in file |
| failure | script | a renumbering script; the suite fails on a duplicate code |
| configuration | suite | the offered paths are a subset of the searched paths; `--create-config` output sources cleanly |
| version | suite | the file run through its deployed path and in its checkout print the same string |
| self-test | harness | `--run-tests` exists and prints `1..N` first |
| state and logs | suite | the suite runs the tool with both roots pointed at temporary directories and asserts no write elsewhere, and no state file under the log root |
| notifies | suite | `--test-mail` with a stub transport |
| unrepresentable, shaped, parsed once, composed | type checker + judgement | pyright strict (`"strict": ["**"]`); the rest memory |
| Python mechanics | linter | ruff: `BLE001` blind except, `FBT001`/`FBT002` positional boolean, `B006` mutable default, `ANN401` `Any`, plus the project's selected rule set |
| shell mechanics | linter + gate | `shellcheck -s <shebang dialect>`, `<shell> -n`; a gate refuses GNU-only flags in a script that targets BSD userland (`head -N`, `sed -r`, `sed -i` without a suffix, `grep -P`, `xargs -r`, `date -d`, `find -printf`, `find -newermt @<epoch>`, `stat -c`) |
| WHEN running commands | gate | a gate refuses a known long command piped straight into `tail`/`head`/`grep` without a capture |
| WHEN committing | gate + setting | a gate refuses `sudo`, `--force`, `+refspec`; the harness setting that adds an AI trailer is off |
| everything else in 2.6 | judgement | memory |

Gates **block** only what is never right: a GNU-only flag in a BSD-targeted
script, a secret literal on a command line, `sudo`, a forced push, a
mutable default. Everything else is **advisory**: fed back as a finding,
never refused -- a blocking lint on style makes the agent fight the gate
instead of writing code.

---

## 4. Adapters

An adapter is the rendering of layers 2 and 3 for one harness, in three
parts: **memory** (the judgement checks in that harness's instruction
format, keyed by the moment they fire), **gates** (the mechanical checks,
run by the harness where it can run things, else by the repository's
pre-commit and the project's own suite), and **proof** (one scenario per
check: a task that triggers it, and the observable that shows it fired,
with the harness, its version and the date of the last run).

Adapters are **rendered from this document by one script and never
written by hand** -- the uniqueness face of CONSISTENT: a hand edit would be a
second copy of a check, and would drift. See `adapters/` for the rendered
ones and `tools/render-adapters` for the script. An agent in a harness that
has no adapter yet renders one from layers 2 and 3, following the shape of
the existing ones.

Three questions decide whether an adapter works, in order, none of them
"the file exists": **loaded?** (the harness shows what instructions it
used), **applied?** (the proof scenarios, run in that harness), **enforced
when not applied?** (every mechanical check has a gate outside the model).

---

## Site parameters

The checks above name five things that differ from one site to the next,
in angle brackets. The spec never states their values: an adopter writes
them once, in a local file beside this one, and every adapter reads them
from there. The list below is the contract -- each entry says which check
consumes it, and a parameter no check consumes does not belong here.

| Parameter | Meaning | Consumed by |
|---|---|---|
| `<name>` | the tool's own name; also the name of its configuration file and of its state directory | configuration, state and logs |
| `<site config dir>` | the directory a site keeps its tools' configuration files in, searched before the user's home | configuration |
| `<per-user state dir>` | the root under which a tool's persistent state lives, per user | state and logs |
| `<per-user log dir>` | the root under which a tool's logs live, per user, and nothing else | state and logs |
| `<shebang dialect>` | the shell every script is written for and linted as | shell mechanics (layer 3) |
