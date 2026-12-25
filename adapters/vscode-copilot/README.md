# VS Code Copilot adapter

Memory = instruction files, gates = a pre-commit configuration, proof = a
scenario list run once per Copilot version. Everything under `.github/`, `AGENTS.md`, `user-profile/` and `agents/` is
rendered from `SPEC.md` and `agents/` -- edit the sources and re-render, never
these files. `.pre-commit-config.yaml` and this README are written by hand.

## Install for every workspace (the usual choice)

1. User settings: `chat.instructionsFilesLocations` -> add the `~/`-relative
   path of `<checkout>/adapters/vscode-copilot/user-profile` (starting with
   `~/`; VS Code refuses a leading `/`), value `true`.
   Nothing is copied; a `git pull` or a re-render updates every session.
2. Confirm `github.copilot.chat.codeGeneration.useInstructionFiles` is on
   (the default).

Alternative: copy the five `user-profile/` files into the profile's
prompts folder (macOS `~/Library/Application Support/Code/User/prompts/`,
Linux `~/.config/Code/User/prompts/`, Windows `%APPDATA%\Code\User\prompts\`).
Copies go stale; re-copy after every render.

## Install for one repository

1. Copy `.github/` (which carries `copilot-instructions.md`, `instructions/`
   and custom agents in `.github/agents/*.agent.md`) and `AGENTS.md` to the
   repository root, paths kept.
2. Copy `.pre-commit-config.yaml`; `pip install pre-commit`;
   `pre-commit install`. Adjust the ruff selection and the pyright call to
   the project; drop the `render-adapters --check` hook unless the
   repository carries the spec itself.

A repository's files are applied in addition to the profile's, not instead.
Custom agents in `.github/agents/*.agent.md` appear in VS Code's Agent
dropdown (`Brainstorm`, `Design`, `Review`, `Tests`, `Build`); read-only roles
(`Brainstorm`, `Design`, `Review`) restrict `tools` to `['read', 'search']`.

## Prove it

1. In a folder with **no** `.github/` of its own, ask Copilot Chat
   anything; expand the references list under the answer:
   `code-quality.instructions.md` and `agent.instructions.md` must be
   listed. This is step 0: the profile set is loaded. Absent means wrong
   path, a glob that does not match, or the setting is off -- fix that
   before anything else.
2. Open a `.py` file, ask again: `python.instructions.md` and
   `tool-face.instructions.md` join the list.
3. Run the scenarios in `PROOF.md`; append under `Runs`: Copilot version,
   VS Code version, date, passed/failed.
4. Repeat step 1 after every VS Code or Copilot update.

## Why the memory is split

`.github/copilot-instructions.md` travels with **every** request, so it
carries only what applies to every edit (the ranked principles, the
by-moment checks). Path-scoped files apply only when a matching file is
in context: `python` (`**/*.py`), `tool-face` (`**/*.py,**/*.sh`),
`shell` (`**/*.sh`). `AGENTS.md` is what agent mode reads: how the agent
itself works. In the profile the first and the last become instruction
files with `applyTo: "**"`, since the profile has no equivalent of either.

## Gates

Copilot has no hook that runs on an edit, so every mechanical check is the
repository's: ruff with the spec's codes, pyright strict, shellcheck and
a shell syntax check, a secrets scan -- before every commit. A harness
that ignores its memory still cannot commit the violation.

## Limits

File names, `applyTo`, `chat.instructionsFilesLocations`, the prompts
folder, `.github/agents/*.agent.md` and the references list are Copilot's
mechanisms as of late 2026 and change often; the render script keeps the
file names in one place.

## Learned

### 2026-12-25 14:56  #FROM:https://code.visualstudio.com/docs/copilot/chat/chat-modes and https://code.visualstudio.com/docs/copilot/customization/overview (articles dated 2026-12-15)

- VS Code Copilot discovers workspace custom agents in `.github/agents/<name>.agent.md`
  (YAML frontmatter with `name`, `description` and optional `tools`, followed by
  the Markdown instructions body).
- Read-only roles restrict `tools: ['read', 'search']`; roles that edit files
  and run tests omit a restricted `tools` list.
- In the Copilot harness, a selected custom agent's instructions are added to
  project custom instructions (`copilot-instructions.md` and
  `.github/instructions/*.instructions.md`) and take precedence if they conflict.
- The legacy Local harness is deprecated (scheduled for removal February 2027);
  the Copilot harness is the target for new custom agents.
