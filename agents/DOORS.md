# Doors: what one step hands to the next

A door is a text with fixed parts. Whoever writes one and whoever reads
one look here, and nowhere else, for what must be in it:

```
 Idea -> Options -> Page -> Design -> TestSet -> Change -> Release
                      \________ Verdict ________/            |
         Fault  <-------------------------------------- Receipt
```

- **A text** (`Design`, `Fault`) is Markdown: one heading per part, in the
  order listed here, none empty. A heading may say more than the part's
  name: `### The output, as it will look` is the part *The output*. A part
  with nothing to say says so: "none", with the reason.
- **A value** (`Kind`, `Hand`) stands inside a text. Its words, if it has a
  fixed set, are listed here.
- **The record** (`Evidence`) is JSON, because commands read it.

`tools/check-door <Type> <file>` refuses a text that lacks a part and names
the part. It asks whether a part is there, never whether it is right: that is
the reader's work. A `Finding` inside a `Verdict` is checked as a text of
its own.

*The asker* is the person the work is for. To change a door, edit it here:
the command reads this file each time it runs.

## Idea

What somebody wants, before anyone knows how.

1. **Handle** -- a short name the idea keeps
2. **Words** -- the asker's own, verbatim
3. **Harm** -- what goes wrong, or stays hard, without it

## Options

The ways to reach an `Idea`, when the way is open.

1. **Options** -- each an `Option`

## Option

1. **What it is**
2. **Example** -- one case of it working
3. **Price** -- what it costs to build and to live with

## Page

The first page of a design, one page long: what the asker says yes to before
any inside is written.

1. **Types** -- each with its meaning
2. **Input and output** -- of the whole topic
3. **Compartments** -- the parts of the solution, and the door between each two

## Design

What a stranger can build from.

1. **Why** -- the harm, with its real case
2. **Executive summary** -- the result, in a few lines
3. **Summary** -- the `Page`, and what follows from it
4. **The README** -- as it will read
5. **The output** -- as it will look, example for example
6. **The build plan** -- each a `Unit`, in the order they are built
7. **The trace** -- what was asked, found, decided and dropped, with the reason

## Unit

One piece of a build plan.

1. **File** -- where it lives
2. **Signature**
3. **Promise** -- what its caller may rely on
4. **Example** -- one call and its result

## Kind

What a review reads. It decides the question asked and what "high" means.

- **idea** -- worth it, and what is missing?
- **design** -- can it be read only one way, and could a stranger build it?
- **code** -- does it do what its door says, and only that?
- **text** -- right at first reading?

## Verdict

A review's answer.

1. **Kind** -- a `Kind`
2. **Hash** -- a `Hash` of exactly what was read
3. **Seats** -- the reviewers that finished
4. **Findings** -- each a `Finding`, or "none"
5. **Passed** -- `yes` or `no`: yes when every seat finished, each weighed the
   others' findings, and no critical and no high one is left. An empty list
   from a reviewer that never finished is no pass.

## Finding

1. **Place** -- file and line, or the heading
2. **Claim** -- what is wrong
3. **Real case** -- an input or a reader for whom it goes wrong
4. **Severity** -- a `Severity`
5. **Text** -- as it should read instead

## Severity

- **critical** -- it loses, exposes or breaks something
- **high** -- it gives a wrong result, or two readers understand two things
- **medium** -- it works, at a cost somebody will notice
- **low** -- better, not needed

## TestSet

Tests written from a door, before the code, by another hand than the code's.

1. **Tests** -- each a `Test`
2. **Red run** -- the command, its output and its exit status

## Test

1. **Title**
2. **Asks about** -- the `Unit` or the `Fault`
3. **Hand** -- the `Hand` that wrote it
4. **First failure** -- what it must show before the code is written; a broken
   import or a skip is none
5. **Wrong result** -- one likely wrong answer it refuses: for EUR 10 plus 20%
   tax the answer is EUR 12, and the test refuses EUR 10

## NoTest

In place of a `TestSet`, when the change brings no behaviour a new test could
ask. A fix of code that no test can ask is a `Blocked` instead.

1. **Kind of change** -- text, tests or a rename
2. **Why** -- why no test can ask it

## Hand

A short key to the record of the session, or the person, that wrote something,
never its name. A session that was restarted, resumed or renamed stays the
same hand.

## Hash

The digest of exact bytes, with its method: `sha256:9f2c...`. A later edit,
however small, is another `Hash`.

## Change

One hand's patch.

1. **Base** -- the commit it was written on
2. **Patch**
3. **Hand** -- the `Hand` that wrote it
4. **Titles** -- the tests it turned green

## Candidate

The unpublished `Change`s of one group in one project, or of one bug.

1. **Base** -- the commit they are joined on
2. **Changes** -- in order, each by the `Hash` of its patch

## Pass

What the gate says of the joined bytes.

1. **Hash** -- the `Hash` of the joined bytes
2. **Hands** -- the `Hand` of each patch
3. **Tests** -- the titles that ran, and their count

## Release

1. **Number**
2. **Hash** -- the `Hash` of the released bytes
3. **Pass** -- the gate's `Pass`
4. **Verdict** -- the joined review's, or why the way asks for none
5. **Full suite** -- its result, its count and its exit status

## Receipt

What a host says of a `Release`.

1. **Host**
2. **Version**
3. **Hash** -- the `Hash` of the bytes installed there
4. **Moment**
5. **Outcome** -- installed, or what failed

## Fault

Something that breaks a written promise.

1. **Typed** -- what was typed or done
2. **Came** -- what came
3. **Expected** -- what should have come
4. **Version** -- of the thing that did it
5. **Promise** -- the sentence it breaks: help, README or comment

## Blocked

Any step may return this in place of its result.

1. **Why**
2. **Waits on** -- whom

## Way

How a change travels. The doors it touches decide, not its importance.

- **design** -- a new thing, or two or more doors change
- **door** -- one door changes: a flag, a key, a signature others call
- **bug** -- no door changes; a written promise is made true again
- **refactoring** -- no behaviour changes, and tests of today's say so
- **no test** -- tests, text or a private rename, by one hand

## Step

The steps that ask the record, in order.

- **tests**
- **build**
- **review**
- **commit**
- **release**
- **deploy**
- **close**

## Evidence

One JSON object per revision of a task, format version 1. Each step writes its
fields and asks only those due by then: a field is due from the first step that
asks for it, on the ways listed. `tools/check-door Evidence --step build
<file>` names each one that is missing and who writes it.

| Field | Written by | Asked by | Ways | Holds |
|---|---|---|---|---|
| `version` | whoever files the task | every step | every way | the format version of this table |
| `task` | whoever files the task | every step | every way | its key |
| `birth` | whoever files the task | every step | every way | when it was filed: a key may be used again |
| `route` | whoever files the task | every step | every way | its `Way` |
| `touches` | whoever files the task | every step | every way | the doors, shared state, permissions and acts that cannot be undone it changes; `none` or `unsure` when that is the answer |
| `decision` | the asker | tests | design | the asker's yes and the `Hash` of the page it was given on; on the way `door` too, when the asker will type or see it |
| `verdict_before_tests` | the review role | tests | design | the `Verdict` on the design, or on the short page of a public door |
| `tests` | the tests role | build, release | every way | the `TestSet` or `NoTest`, the commit it was written on, and where the tests stand: prepared, on origin or in the candidate |
| `build` | the build role | review, commit | every way | the `Hash` of the patch, its `Hand`, the red run on its base and the green run |
| `verdict_on_joined_code` | the review role | commit | design, refactoring | the `Verdict` and the `Hash` of what it read; on other ways too, when a public door or an existing promise changes |
| `proof_of_tests` | the gate | commit | design, door, bug, refactoring | each named test's result without the patch, with it, and against its wrong result |
| `landed_commit` | the publish | release | every way | the commit, seen on origin |
| `release` | the release | deploy | every way | the `Release` |
| `receipts` | the deployment | close | every way | a `Receipt` per host |

A project that is not deployed anywhere is finished once it has landed: nobody
asks its record for the steps after that.
