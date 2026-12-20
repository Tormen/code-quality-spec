#!/usr/bin/env python3
"""Claude Code gates for the code-quality spec -- the mechanical half.

usage: gate.py [-h] [--version] [--run-tests [FILTER]] <pre-write|pre-bash|post-write>

Claude Code runs a hook with the tool call as JSON on standard input. A
gate that refuses exits 2 with the reason on standard error; everything
else exits 0. Only what is never right is refused (a GNU-only flag in a
shell script written for BSD userland, a secret literal in a command, a
mutable default in a Python signature, `sudo`, a forced push, a long
command piped straight into tail/head/grep without a capture, a whole
`--run-tests` suite, a CPU burner or the same tests run again in a loop
-- the last two also in a shell script written to run them -- and any
edit of a file whose `<!-- gate:written-by <command> -->` line names the
one command that writes it); the
post-write gate is advisory: it runs the linters it finds and prints their
findings as context.

Standard library only, Python 3.9 or later; runs the same on macOS, Linux
and Windows (the BSD-flag check applies only to shell files).

settings.json (see settings.snippet.json beside this file):
  PreToolUse  Write|Edit -> python3 <path>/gate.py pre-write
  PreToolUse  Bash       -> python3 <path>/gate.py pre-bash
  PostToolUse Write|Edit -> python3 <path>/gate.py post-write
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

VERSION = "0.1"
EXIT_REFUSE = 2
EXIT_SOFTWARE = 70
EXIT_INTERRUPT = 130


class Err(Exception):
    def __init__(self, code: str, text: str, exit_code: int = 1) -> None:
        super().__init__(text)
        self.code = code
        self.text = text
        self.exit_code = exit_code


def err(code: str, text: str, exit_code: int = 1) -> Err:
    return Err(code, text, exit_code)


@dataclass(frozen=True)
class Finding:
    """One refusal: the check that fired and what it saw."""

    check: str
    what: str


# --- shell command parsing & checks -------------------------------------------

_SHELL_INTERPRETERS = frozenset({"sh", "dash", "bash", "zsh", "ksh"})
_DATA_COMMANDS = frozenset({"grep", "egrep", "fgrep", "rg", "sed", "awk", "gawk", "mawk", "nawk", "echo", "printf"})
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_FD_REDIR_RE = re.compile(r"\d+(?:<<-?|<<<|>>|>\|?|<>|<&|>&|<)")
_WORD_BOUNDARY_CHARS = frozenset(" \t\n\r;&|<>()")


@dataclass(frozen=True)
class Token:
    """One shell word: unquoted value, raw source slice, and whether quoted."""

    text: str
    raw: str
    quoted: bool


@dataclass(frozen=True)
class LoopFrame:
    """An enclosing for/while/until loop."""

    kind: str
    var: str
    words: tuple[Token, ...]


@dataclass(frozen=True)
class SimpleCmd:
    """One parsed simple command with its assignments, redirects, and enclosing loops."""

    assigns: tuple[Token, ...]
    words: tuple[Token, ...]
    redirects: tuple[tuple[str, str], ...]
    loops: tuple[LoopFrame, ...]


@dataclass(frozen=True)
class Pipeline:
    """Simple commands connected by `|` or `|&`."""

    cmds: tuple[SimpleCmd, ...]


class _ShellParser:
    """Linear-time POSIX-subset shell parser that separates calls from comments, heredocs, and data."""

    def __init__(self, src: str, loops: list[LoopFrame], out: list[Pipeline]) -> None:
        self.src = src
        self.n = len(src)
        self.i = 0
        self.loops = loops
        self.out = out
        self.pending_heredocs: list[tuple[str, bool, list[Token]]] = []

    def parse(self) -> None:
        self._parse_stream(stop_at_rparen=False)

    def _skip_hws(self) -> None:
        while self.i < self.n:
            c = self.src[self.i]
            if c in " \t":
                self.i += 1
            elif c == "\\" and self.i + 1 < self.n and self.src[self.i + 1] == "\n":
                self.i += 2
            else:
                break

    def _skip_comment(self) -> None:
        if self.i < self.n and self.src[self.i] == "#":
            nl = self.src.find("\n", self.i)
            self.i = self.n if nl == -1 else nl

    def _consume_newline(self) -> None:
        if self.i < self.n and self.src[self.i] == "\n":
            self.i += 1
        if not self.pending_heredocs:
            return
        pending = self.pending_heredocs
        self.pending_heredocs = []
        for delim, strip_tabs, owner_words in pending:
            body_start = self.i
            body_end = self.i
            while self.i < self.n:
                nl = self.src.find("\n", self.i)
                line_end = self.n if nl == -1 else nl
                line = self.src[self.i:line_end]
                check_line = line.lstrip("\t") if strip_tabs else line
                body_end = self.i
                self.i = self.n if nl == -1 else nl + 1
                if check_line == delim:
                    break
            else:
                body_end = self.n
            if owner_words and Path(owner_words[0].text).name in _SHELL_INTERPRETERS:
                _ShellParser(self.src[body_start:body_end], list(self.loops), self.out).parse()

    def _skip_arith(self) -> str:
        # Enter on `((` or `$((`; consume balanced double-parens.
        start = self.i
        if self.src[self.i:self.i + 3] == "$((":
            self.i += 3
        else:
            self.i += 2
        depth = 2
        while self.i < self.n and depth > 0:
            c = self.src[self.i]
            if c == "\\" and self.i + 1 < self.n:
                self.i += 2
            elif c == "'":
                end = self.src.find("'", self.i + 1)
                self.i = self.n if end == -1 else end + 1
            elif c == '"':
                self.i += 1
                while self.i < self.n and self.src[self.i] != '"':
                    if self.src[self.i] == "\\" and self.i + 1 < self.n:
                        self.i += 2
                    else:
                        self.i += 1
                if self.i < self.n:
                    self.i += 1
            elif c == "(":
                depth += 1
                self.i += 1
            elif c == ")":
                depth -= 1
                self.i += 1
            else:
                self.i += 1
        return self.src[start:self.i]

    def _scan_param_exp(self) -> str:
        # Enter on `${`; consume balanced braces and parse any nested `$(...)` or backticks.
        start = self.i
        self.i += 2
        depth = 1
        while self.i < self.n and depth > 0:
            c = self.src[self.i]
            if c == "\\" and self.i + 1 < self.n:
                self.i += 2
            elif c == "'":
                end = self.src.find("'", self.i + 1)
                self.i = self.n if end == -1 else end + 1
            elif c == '"':
                self._read_dquote_into([])
            elif c == "$" and self.src[self.i:self.i + 3] == "$((":
                self._skip_arith()
            elif c == "$" and self.src[self.i:self.i + 2] == "$(":
                self.i += 2
                self._parse_stream(stop_at_rparen=True)
            elif c == "$" and self.src[self.i:self.i + 2] == "${":
                self._scan_param_exp()
            elif c == "`":
                self._scan_backtick(in_dquote=False)
            elif c == "{":
                depth += 1
                self.i += 1
            elif c == "}":
                depth -= 1
                self.i += 1
            else:
                self.i += 1
        return self.src[start:self.i]

    def _scan_backtick(self, *, in_dquote: bool) -> str:
        start = self.i
        self.i += 1
        parts: list[str] = []
        escapes = ('"', "\\", "$", "`") if in_dquote else ("\\", "$", "`")
        while self.i < self.n:
            c = self.src[self.i]
            if c == "`":
                self.i += 1
                break
            if c == "\\" and self.i + 1 < self.n:
                nxt = self.src[self.i + 1]
                if nxt == "\n":
                    self.i += 2
                    continue
                if nxt in escapes:
                    parts.append(nxt)
                    self.i += 2
                    continue
            parts.append(c)
            self.i += 1
        _ShellParser("".join(parts), list(self.loops), self.out).parse()
        return self.src[start:self.i]

    def _read_dquote_into(self, parts: list[str]) -> None:
        self.i += 1  # consume opening `"`
        while self.i < self.n:
            c = self.src[self.i]
            if c == '"':
                self.i += 1
                break
            if c == "\\":
                if self.i + 1 < self.n:
                    nxt = self.src[self.i + 1]
                    if nxt == "\n":
                        self.i += 2
                    elif nxt in ('"', "\\", "$", "`"):
                        parts.append(nxt)
                        self.i += 2
                    else:
                        parts.append("\\" + nxt)
                        self.i += 2
                else:
                    parts.append("\\")
                    self.i += 1
            elif c == "$":
                if self.src[self.i:self.i + 3] == "$((":
                    parts.append(self._skip_arith())
                elif self.src[self.i:self.i + 2] == "$(":
                    sub_start = self.i
                    self.i += 2
                    self._parse_stream(stop_at_rparen=True)
                    parts.append(self.src[sub_start:self.i])
                elif self.src[self.i:self.i + 2] == "${":
                    parts.append(self._scan_param_exp())
                else:
                    parts.append("$")
                    self.i += 1
            elif c == "`":
                parts.append(self._scan_backtick(in_dquote=True))
            else:
                j = self.i
                while j < self.n and self.src[j] not in '"\\$`':
                    j += 1
                parts.append(self.src[self.i:j])
                self.i = j

    def _read_word(self) -> Token:
        start = self.i
        parts: list[str] = []
        quoted = False
        while self.i < self.n:
            c = self.src[self.i]
            if c in _WORD_BOUNDARY_CHARS:
                break
            if c == "\\":
                if self.i + 1 < self.n and self.src[self.i + 1] == "\n":
                    self.i += 2
                    continue
                if self.i + 1 < self.n:
                    parts.append(self.src[self.i + 1])
                    quoted = True
                    self.i += 2
                else:
                    parts.append("\\")
                    self.i += 1
            elif c == "'":
                quoted = True
                self.i += 1
                end = self.src.find("'", self.i)
                if end == -1:
                    parts.append(self.src[self.i:])
                    self.i = self.n
                else:
                    parts.append(self.src[self.i:end])
                    self.i = end + 1
            elif c == '"':
                quoted = True
                self._read_dquote_into(parts)
            elif c == "$":
                if self.src[self.i:self.i + 2] == "$'":
                    quoted = True
                    self.i += 2
                    while self.i < self.n and self.src[self.i] != "'":
                        if self.src[self.i] == "\\" and self.i + 1 < self.n:
                            parts.append(self.src[self.i:self.i + 2])
                            self.i += 2
                        else:
                            parts.append(self.src[self.i])
                            self.i += 1
                    if self.i < self.n:
                        self.i += 1
                elif self.src[self.i:self.i + 3] == "$((":
                    parts.append(self._skip_arith())
                elif self.src[self.i:self.i + 2] == "$(":
                    sub_start = self.i
                    self.i += 2
                    self._parse_stream(stop_at_rparen=True)
                    parts.append(self.src[sub_start:self.i])
                elif self.src[self.i:self.i + 2] == "${":
                    parts.append(self._scan_param_exp())
                else:
                    parts.append("$")
                    self.i += 1
            elif c == "`":
                parts.append(self._scan_backtick(in_dquote=False))
            else:
                j = self.i
                while j < self.n and self.src[j] not in " \t\n\r;&|<>()\\'\"$`":
                    j += 1
                parts.append(self.src[self.i:j])
                self.i = j
        return Token("".join(parts), self.src[start:self.i], quoted)

    def _read_op(self) -> str:
        for op in (";;&", ";;", ";&", "&&", "||", "|&", "<<-", "<<<", "<<", "&>>", "&>", ">>", ">|", "<>", "<&", ">&"):
            if self.src.startswith(op, self.i):
                self.i += len(op)
                return op
        op = self.src[self.i]
        self.i += 1
        return op

    def _read_redirect(self, fd: str, op: str, cur_words: list[Token], cur_redirects: list[tuple[str, str]]) -> None:
        if op in ("<<", "<<-"):
            self._skip_hws()
            if self.i < self.n and self.src[self.i] not in "\n;&|<>()":
                delim = self._read_word().text
                self.pending_heredocs.append((delim, op == "<<-", cur_words))
            return
        if op in ("<&", ">&") and self.i < self.n and (self.src[self.i].isdigit() or self.src[self.i] == "-"):
            j = self.i
            while j < self.n and (self.src[j].isdigit() or self.src[j] == "-"):
                j += 1
            target = "&" + self.src[self.i:j]
            self.i = j
            cur_redirects.append((fd + op[0], target))
            return
        self._skip_hws()
        target = ""
        if self.i < self.n and self.src[self.i] not in "\n;&|<>()":
            target = self._read_word().text
        cur_redirects.append((fd + op, target))

    def _parse_for_header(self) -> LoopFrame:
        self._skip_hws()
        if self.src[self.i:self.i + 2] == "((":
            self._skip_arith()
            return LoopFrame("for", "", ())
        if self.i >= self.n or self.src[self.i] in "\n;&|<>()":
            return LoopFrame("for", "", ())
        var_tok = self._read_word()
        self._skip_hws()
        words: list[Token] = []
        # Optional `in word...` up to `;`, `\n`, `&`, or `do`.
        if self.src[self.i:self.i + 2] == "in" and (self.i + 2 >= self.n or self.src[self.i + 2] in " \t\n;&|"):
            self.i += 2
            while self.i < self.n:
                self._skip_hws()
                self._skip_comment()
                if self.i >= self.n or self.src[self.i] in "\n;&|()":
                    break
                w = self._read_word()
                if not w.quoted and w.text == "do":
                    break
                words.append(w)
        return LoopFrame("for", var_tok.text, tuple(words))

    def _parse_case_header(self) -> None:
        self._skip_hws()
        if self.i < self.n and self.src[self.i] not in "\n;&|<>()":
            self._read_word()
        while self.i < self.n:
            self._skip_hws()
            self._skip_comment()
            if self.i >= self.n:
                break
            if self.src[self.i] == "\n":
                self._consume_newline()
                continue
            if self.src[self.i] in ";&|<>()":
                break
            w = self._read_word()
            if not w.quoted and w.text == "in":
                break

    def _parse_stream(self, *, stop_at_rparen: bool) -> None:
        cur_assigns: list[Token] = []
        cur_words: list[Token] = []
        cur_redirects: list[tuple[str, str]] = []
        pipe_cmds: list[SimpleCmd] = []
        case_stack: list[str] = []
        case_pat_has_tok = False
        _lead_kw = frozenset({"if", "then", "elif", "else", "fi", "do", "!", "{", "}"})

        def flush_cmd() -> None:
            nonlocal cur_assigns, cur_words, cur_redirects
            if not (cur_assigns or cur_words or cur_redirects):
                return
            cmd = SimpleCmd(tuple(cur_assigns), tuple(cur_words), tuple(cur_redirects), tuple(self.loops))
            pipe_cmds.append(cmd)
            cur_assigns = []
            cur_words = []
            cur_redirects = []
            prog, args = effective_cmd(cmd.words)
            if prog in _SHELL_INTERPRETERS:
                script = _shell_c_arg(args)
                if script is not None:
                    _ShellParser(script, list(self.loops), self.out).parse()
            elif prog == "eval":
                eval_args = args[1:] if args and args[0].text == "--" else args
                if eval_args:
                    _ShellParser(" ".join(t.text for t in eval_args), list(self.loops), self.out).parse()

        def flush_pipeline() -> None:
            flush_cmd()
            if pipe_cmds:
                self.out.append(Pipeline(tuple(pipe_cmds)))
                pipe_cmds.clear()

        while self.i < self.n:
            self._skip_hws()
            self._skip_comment()
            if self.i >= self.n:
                break
            c = self.src[self.i]
            if case_stack and case_stack[-1] == "case_pattern":
                if c == "\n":
                    self._consume_newline()
                    continue
                if c == ")":
                    self.i += 1
                    case_stack[-1] = "case_body"
                    case_pat_has_tok = False
                    continue
                if c in "(|":
                    self.i += 1
                    case_pat_has_tok = True
                    continue
                if c in ";&<>":
                    self.i += 1
                    continue
                tok = self._read_word()
                if not case_pat_has_tok and not tok.quoted and tok.text == "esac":
                    case_stack.pop()
                else:
                    case_pat_has_tok = True
                continue

            if c == "\n":
                in_open_pipe = bool(pipe_cmds) and not (cur_assigns or cur_words or cur_redirects)
                if not in_open_pipe:
                    flush_pipeline()
                self._consume_newline()
                continue

            if stop_at_rparen and c == ")":
                flush_pipeline()
                self.i += 1
                return

            # Function definition `name()`
            if c == "(" and len(cur_words) == 1 and not cur_assigns:
                j = self.i + 1
                while j < self.n and self.src[j] in " \t":
                    j += 1
                if j < self.n and self.src[j] == ")":
                    self.i = j + 1
                    cur_words.clear()
                    continue

            if c == "(" and self.src[self.i:self.i + 2] == "((":
                flush_pipeline()
                self._skip_arith()
                continue

            if c == "(":
                flush_pipeline()
                self.i += 1
                self._parse_stream(stop_at_rparen=True)
                continue

            if c == ")":
                flush_pipeline()
                self.i += 1
                continue

            if c in ";&|":
                op = self._read_op()
                if op in ("|", "|&"):
                    flush_cmd()
                elif op in (";;", ";&", ";;&"):
                    flush_pipeline()
                    if case_stack:
                        case_stack[-1] = "case_pattern"
                        case_pat_has_tok = False
                else:
                    flush_pipeline()
                continue

            # FD-prefixed redirection like `2>&1` or `2>/dev/null`
            if c.isdigit():
                m_fd = _FD_REDIR_RE.match(self.src, self.i)
                if m_fd:
                    fd_end = self.i
                    while self.src[fd_end].isdigit():
                        fd_end += 1
                    fd = self.src[self.i:fd_end]
                    self.i = fd_end
                    op = self._read_op()
                    self._read_redirect(fd, op, cur_words, cur_redirects)
                    continue

            if c in "<>":
                op = self._read_op()
                self._read_redirect("", op, cur_words, cur_redirects)
                continue

            tok = self._read_word()
            at_cmd_pos = not cur_words and not cur_assigns
            if at_cmd_pos and not tok.quoted:
                if tok.text in _lead_kw:
                    continue
                if tok.text == "function":
                    self._skip_hws()
                    if self.i < self.n and self.src[self.i] not in "\n;&|<>()":
                        self._read_word()
                        self._skip_hws()
                        if self.src[self.i:self.i + 2] == "()":
                            self.i += 2
                    continue
                if tok.text in ("while", "until"):
                    self.loops.append(LoopFrame(tok.text, "", ()))
                    continue
                if tok.text == "for":
                    self.loops.append(self._parse_for_header())
                    continue
                if tok.text == "done":
                    if self.loops:
                        self.loops.pop()
                    continue
                if tok.text == "case":
                    self._parse_case_header()
                    case_stack.append("case_pattern")
                    case_pat_has_tok = False
                    continue
                if tok.text == "esac":
                    if case_stack:
                        case_stack.pop()
                    continue

            if not cur_words and "=" in tok.raw:
                eq = tok.raw.find("=")
                if eq > 0 and _IDENT_RE.fullmatch(tok.raw[:eq]):
                    cur_assigns.append(tok)
                    continue

            cur_words.append(tok)

        flush_pipeline()


def parse_shell(text: str) -> list[Pipeline]:
    """Parse shell commands and pipelines out of `text`, ignoring comments, heredoc data, and case patterns."""
    out: list[Pipeline] = []
    _ShellParser(text, [], out).parse()
    return out


def _shell_c_arg(args: tuple[Token, ...]) -> str | None:
    i = 0
    while i < len(args):
        w = args[i].text
        if w == "--":
            break
        if w in ("-o", "+o"):
            i += 2
            continue
        if w.startswith("-") and not w.startswith("--"):
            if "c" in w[1:]:
                return args[i + 1].text if i + 1 < len(args) else None
            i += 1
            continue
        break
    return None


def effective_cmd(words: tuple[Token, ...]) -> tuple[str, tuple[Token, ...]]:
    """Unwrap `env`/`exec`/`nohup`/`time`/`nice`/`command` prefixes; return `(prog_name, args)`."""
    i = 0
    while i < len(words):
        prog = Path(words[i].text).name
        if prog in ("nohup", "time"):
            i += 1
            continue
        if prog == "exec":
            i += 1
            while i < len(words) and words[i].text.startswith("-") and words[i].text != "--":
                i += 2 if words[i].text == "-a" else 1
            if i < len(words) and words[i].text == "--":
                i += 1
            continue
        if prog == "nice":
            i += 1
            if i < len(words) and words[i].text == "-n":
                i += 2
            elif i < len(words) and re.fullmatch(r"-\d+", words[i].text):
                i += 1
            continue
        if prog == "command":
            j = i + 1
            query = False
            while j < len(words) and words[j].text.startswith("-") and words[j].text != "--":
                if "v" in words[j].text or "V" in words[j].text:
                    query = True
                j += 1
            if query:
                return ("command", words[i + 1:])
            if j < len(words) and words[j].text == "--":
                j += 1
            i = j
            continue
        if prog == "env":
            j = i + 1
            while j < len(words):
                w = words[j].text
                if w == "--":
                    j += 1
                    break
                if w.startswith("-"):
                    j += 2 if w in ("-u", "-C", "-S") else 1
                    continue
                if "=" in w and _IDENT_RE.fullmatch(w.split("=", 1)[0]):
                    j += 1
                    continue
                break
            i = j
            continue
        return (prog, words[i + 1:])
    return ("", ())


def _has_short_flag(args: tuple[Token, ...], flag_char: str, takes_arg: frozenset[str], stop_at_non_flag: bool = False) -> str | None:
    takes_chars = {f[1] for f in takes_arg if len(f) == 2}
    i = 0
    while i < len(args):
        w = args[i].text
        if w == "--":
            break
        if w.startswith("-") and len(w) > 1 and not w.startswith("--"):
            took_next = False
            for idx, ch in enumerate(w[1:]):
                if ch == flag_char:
                    return w
                if ch in takes_chars:
                    # Remainder of this flag word (or the next arg if nothing follows) is the option's argument.
                    if idx + 2 >= len(w):
                        took_next = True
                    break
            i += 2 if took_next else 1
            continue
        if stop_at_non_flag:
            break
        i += 1
    return None


def _sed_bare_i(args: tuple[Token, ...]) -> str | None:
    """`-i <word>` as BSD sed reads it, when that reading cannot be what was meant (GNU's bare -i), else None.

    BSD's -i always takes an argument: attached (-i.bak) or the next word (-i '', -i .bak). Written for
    GNU, `sed -i 's/a/b/' x` makes the script the suffix and x the script. Refused when the word taken
    as the suffix is an option, or when after it no script and file are left.
    """
    script_given = False
    suffix_at: int | None = None
    operands = 0
    i = 0
    while i < len(args):
        w = args[i].text
        if w == "--":
            operands += len(args) - i - 1
            break
        if w.startswith("-") and len(w) > 1 and not w.startswith("--"):
            took_next = False
            for idx, ch in enumerate(w[1:]):
                rest = w[idx + 2:]
                if ch in "ef":
                    script_given = True
                    took_next = not rest
                    break
                if ch == "i":
                    if not rest:
                        suffix_at = i
                        took_next = True
                    break
            i += 2 if took_next else 1
            continue
        operands += 1
        i += 1
    if suffix_at is None:
        return None
    flag = args[suffix_at].text
    if suffix_at + 1 >= len(args):
        return flag
    suffix = args[suffix_at + 1]
    if suffix.text.startswith("-"):
        return f"{flag} {suffix.raw}"
    if operands < (0 if script_given else 1) + 1:
        return f"{flag} {suffix.raw}"
    return None


def bsd_findings(prog: str, args: tuple[Token, ...]) -> list[Finding]:
    """GNU-only flags in one parsed command, checked for BSD userland (macOS)."""
    out: list[Finding] = []
    if prog in ("head", "tail"):
        for a in args:
            if a.text == "--":
                break
            if re.fullmatch(r"-\d+", a.text):
                out.append(Finding("shell mechanics (BSD userland)", f"head/tail -N (use -n N): `{prog} {a.text}`"))
                break
    elif prog == "sed":
        hit = _has_short_flag(args, "r", frozenset({"-e", "-f"}))
        if hit:
            out.append(Finding("shell mechanics (BSD userland)", f"sed -r (use -E): `sed {hit}`"))
        bare_i = _sed_bare_i(args)
        if bare_i:
            out.append(Finding("shell mechanics (BSD userland)", f"sed -i without a suffix (BSD reads the next word as the suffix; use -i '' or -i.bak): `sed {bare_i}`"))
    elif prog in ("grep", "egrep", "fgrep"):
        hit = _has_short_flag(args, "P", frozenset({"-e", "-f", "-m", "-A", "-B", "-C"}))
        if hit:
            out.append(Finding("shell mechanics (BSD userland)", f"grep -P (use -E): `{prog} {hit}`"))
    elif prog == "xargs":
        hit = _has_short_flag(args, "r", frozenset({"-E", "-I", "-J", "-L", "-n", "-P", "-s", "-d", "-a"}), stop_at_non_flag=True)
        if hit:
            out.append(Finding("shell mechanics (BSD userland)", f"xargs -r: `xargs {hit}`"))
    elif prog == "date":
        hit = _has_short_flag(args, "d", frozenset({"-f", "-r", "-v"}))
        if hit:
            out.append(Finding("shell mechanics (BSD userland)", f"date -d: `date {hit}`"))
    elif prog == "find":
        i = 0
        in_exec = False
        while i < len(args):
            w = args[i].text
            if in_exec:
                if w in (";", "+"):
                    in_exec = False
                i += 1
                continue
            if w in ("-exec", "-execdir", "-ok", "-okdir"):
                in_exec = True
                i += 1
                continue
            if w == "-printf":
                out.append(Finding("shell mechanics (BSD userland)", "find -printf: `find ... -printf`"))
                break
            if re.fullmatch(r"-newer[aBcm]t", w) and i + 1 < len(args) and args[i + 1].text.startswith("@"):
                out.append(Finding("shell mechanics (BSD userland)", f"find -newermt @epoch (use a reference file and -newer): `find ... {w} {args[i + 1].text}`"))
                break
            i += 1
    elif prog == "stat":
        hit = _has_short_flag(args, "c", frozenset({"-f", "-t"}))
        if hit:
            out.append(Finding("shell mechanics (BSD userland)", f"stat -c: `stat {hit}`"))
    return out


# A secret literal on a command line or in code that builds one.
# A quoted value that is written out: a double-quoted one opening with `$` is a variable, no literal.
_LITERAL = r"""(?:'[^'\s]{4,}'|"(?!\$)[^"\s]{4,}")"""
# A short flag takes a password only in the commands named here: `-p` and `-w` alone are mkdir's, cp's, test's.
_SHORT_FLAG = r"(?:(?:mysql\w*|mariadb[\w-]*|sshpass)\b[^\n;&|]*?\s-p|security\b[^\n;&|]*?\s-w)"
SECRET_LITERALS: list[tuple[str, re.Pattern[str]]] = [
    ("password literal", re.compile(rf"(?i)(?<![\w-])(--?password|--pass)[= \t]*{_LITERAL}")),
    ("password literal", re.compile(rf"(?<![\w-]){_SHORT_FLAG}[ \t]*{_LITERAL}")),
    ("password=literal", re.compile(rf"(?i)(password|passwd|pwd)\s*=\s*{_LITERAL}")),
    ("token/key literal", re.compile(r"(?i)(api[_-]?key|token|secret)\s*=\s*['\"][A-Za-z0-9_\-]{16,}['\"]")),
    ("user:password in URL", re.compile(r"://[^/\s:@]+:[^/\s@]{4,}@")),
]

_DEF_OPEN = re.compile(r"\bdef\s+\w+\s*\(")
_MUTABLE_VALUE = re.compile(r"=\s*(\[\]|\{\}|set\(\)|list\(\)|dict\(\))")


def mutable_default(text: str) -> str | None:
    """The first parameter list holding a mutable default, or None.

    The parameter list is found by matching parentheses from the opening
    one to its closing one, so an assignment to an empty container in the
    BODY of the function is never mistaken for a default -- a regex that
    spanned the whole definition did exactly that, against this file.
    """
    for m in _DEF_OPEN.finditer(text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            c = text[i]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            i += 1
        params = text[m.end():i - 1]
        v = _MUTABLE_VALUE.search(params)
        if v:
            return f"{text[m.start():m.end()]}... {v.group(0)}"
    return None


def _is_sudo_cmd(prog: str, args: tuple[Token, ...]) -> bool:
    if prog == "sudo":
        return True
    if prog == "xargs":
        i = 0
        takes = frozenset({"-E", "-I", "-J", "-L", "-n", "-P", "-s", "-d", "-a"})
        while i < len(args):
            w = args[i].text
            if w == "--":
                i += 1
                break
            if w in takes:
                i += 2
                continue
            if w.startswith("-") and len(w) > 1:
                i += 1
                continue
            return Path(w).name == "sudo"
    return False


def _is_forced_push(prog: str, args: tuple[Token, ...]) -> bool:
    if prog != "git":
        return False
    i = 0
    takes = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--exec-path", "--config-env"})
    while i < len(args):
        w = args[i].text
        if w in takes:
            i += 2
            continue
        if w.startswith("-"):
            i += 1
            continue
        break
    if i >= len(args) or args[i].text != "push":
        return False
    seen_dd = False
    for a in args[i + 1:]:
        w = a.text
        if w == "--" and not seen_dd:
            seen_dd = True
            continue
        if not seen_dd:
            if w in ("--force", "--force-with-lease", "--mirror") or w.startswith("--force-with-lease="):
                return True
            if w.startswith("-") and not w.startswith("--") and "f" in w[1:]:
                return True
        if w.startswith("+refs/") or re.match(r"^\+\w+", w):
            return True
    return False


def _run_tests_call(prog: str, args: tuple[Token, ...]) -> tuple[bool, Token | None]:
    if not prog or prog in _DATA_COMMANDS or prog == "git":
        return (False, None)
    for i, a in enumerate(args):
        if a.text == "--run-tests":
            return (True, args[i + 1] if i + 1 < len(args) else None)
        if a.text.startswith("--run-tests="):
            return (True, Token(a.text.split("=", 1)[1], a.raw, a.quoted))
    return (False, None)


def _is_full_suite(prog: str, args: tuple[Token, ...]) -> bool:
    has_rt, nxt = _run_tests_call(prog, args)
    if not has_rt:
        return False
    if nxt is None or nxt.text == "":  # an empty filter matches every test
        return True
    return nxt.text.startswith("-") and nxt.text not in ("--changed", "--titles", "--list")


def _is_burner(cmd: SimpleCmd, prog: str) -> bool:
    if prog in ("stress", "stress-ng"):
        return True
    if prog == "yes":
        return any(op in (">", ">>", ">|", "1>", "1>>", "&>", "&>>") and target == "/dev/null" for op, target in cmd.redirects)
    return False


def _is_suite_loop(cmd: SimpleCmd, prog: str, args: tuple[Token, ...]) -> bool:
    has_rt, nxt = _run_tests_call(prog, args)
    if not has_rt or not cmd.loops:
        return False
    for loop in cmd.loops:
        if loop.kind != "for" or not loop.var or not loop.words:
            return True
        if any("$" in w.raw for w in loop.words):
            return True
        unquoted = [w.text for w in loop.words]
        if len(set(unquoted)) != len(unquoted):
            return True
        if nxt is None or re.search(rf"\$\{{?{re.escape(loop.var)}\b", nxt.raw) is None:
            return True
    return False


def _is_long_cmd(prog: str, args: tuple[Token, ...]) -> bool:
    if _run_tests_call(prog, args)[0]:
        return True
    if prog in ("pytest", "make", "tox"):
        return True
    if prog == "npm" and args and args[0].text == "test":
        return True
    return prog == "cargo" and bool(args) and args[0].text in ("test", "build")


def _pipeline_needs_capture(pipeline: Pipeline) -> bool:
    long_idx: int | None = None
    for idx, cmd in enumerate(pipeline.cmds):
        prog, args = effective_cmd(cmd.words)
        if _is_long_cmd(prog, args):
            long_idx = idx
            break
    if long_idx is None:
        return False
    has_reader = any(effective_cmd(cmd.words)[0] in ("tail", "head", "grep") for cmd in pipeline.cmds[long_idx + 1:])
    if not has_reader:
        return False
    for cmd in pipeline.cmds:
        prog, _ = effective_cmd(cmd.words)
        if prog == "tee":
            return False
        if any(op in (">", ">>", ">|", "1>", "1>>", "&>", "&>>") and not target.startswith("&") for op, target in cmd.redirects):
            return False
    return True


def _secret_findings_cmd(cmd: SimpleCmd) -> list[Finding]:
    parts: list[str] = [t.raw for t in cmd.assigns]
    prog, _ = effective_cmd(cmd.words)
    if cmd.words and prog not in _DATA_COMMANDS:
        if prog == "git":
            filtered: list[Token] = [cmd.words[0]]
            skip_next = False
            for a in cmd.words[1:]:
                if skip_next:
                    skip_next = False
                    continue
                if a.text in ("-m", "--message", "--grep"):
                    skip_next = True
                    continue
                if a.text.startswith(("--message=", "--grep=")):
                    continue
                filtered.append(a)
            parts.extend(t.raw for t in filtered)
        else:
            parts.extend(t.raw for t in cmd.words)
    if not parts:
        return []
    line = " ".join(parts)
    out: list[Finding] = []
    for name, pat in SECRET_LITERALS:
        m = pat.search(line)
        if m:
            out.append(Finding("secret", f"{name}: `{m.group(0)[:40]}`"))
    return out


def loads_machine(text: str) -> bool:
    """True for a CPU burner and for a loop that runs the same tests again.

    One loop is no repeat: a `for` whose variable is the suite's filter
    and whose words, written out, all differ -- each pass runs other tests.
    """
    for pipeline in parse_shell(text):
        for cmd in pipeline.cmds:
            prog, args = effective_cmd(cmd.words)
            if _is_burner(cmd, prog) or _is_suite_loop(cmd, prog, args):
                return True
    return False


SHELL_SUFFIXES = {".sh", ".bash", ".dash", ".zsh"}
SHEBANG_SHELL = re.compile(r"^#!\s*\S*/(env\s+)?(sh|dash|bash|zsh|ksh)\b")


def is_shell(path: str, text: str) -> bool:
    return Path(path).suffix in SHELL_SUFFIXES or bool(SHEBANG_SHELL.match(text))


def is_python(path: str, text: str) -> bool:
    return Path(path).suffix == ".py" or text.startswith("#!") and "python" in text.split("\n", 1)[0]


# --- the gates ---------------------------------------------------------------

_ALLOW = re.compile(r"gate:allow\s+([a-z-]+)")


def allowed(text: str) -> set[str]:
    """Checks a file opts out of, by a `gate:allow <check>` token in it.

    For files whose job is to contain the pattern -- a test fixture with a
    sample password, a document listing the forbidden flags. Used
    sparingly; the token is visible in review.
    """
    return set(_ALLOW.findall(text))


# a line of its own, so a file that only quotes the marker (this one, a document) is not owned
_WRITTEN_BY = re.compile(r"^<!-- gate:written-by (.+?) -->$", re.M)


def written_by(text: str) -> str:
    """The command a file names as its one writer, by a line
    `<!-- gate:written-by <command> -->`; "" when it names none.

    For files a tool keeps -- ids, stamps, a lock -- that a hand edit
    would corrupt without an error. No `gate:allow` lifts it: the
    tool writes the file itself, not through an editor's Write or Edit.
    """
    m = _WRITTEN_BY.search(text)
    return m.group(1) if m else ""


def check_write(path: str, text: str, on_disk: str = "") -> list[Finding]:
    """pre-write: what a Write's content or an Edit's new_string must not contain.

    `on_disk` is the file as it is before the call: an Edit's new_string
    is a fragment, so the file's `gate:allow` tokens, its shebang and its
    `gate:written-by` line are read from there.
    """
    out: list[Finding] = []
    owner = written_by(on_disk) or written_by(text)
    if owner:
        out.append(Finding("written-by", f"{Path(path).name} is written by `{owner}` only -- run that, never an edit"))
    skip = allowed(text) | allowed(on_disk)
    shell = is_shell(path, text) or is_shell(path, on_disk)
    if shell:
        pipelines = parse_shell(text)
        cmds = [cmd for p in pipelines for cmd in p.cmds]
        if "bsd" not in skip:
            for cmd in cmds:
                prog, args = effective_cmd(cmd.words)
                out += bsd_findings(prog, args)
        if "sudo" not in skip and any(_is_sudo_cmd(*effective_cmd(cmd.words)) for cmd in cmds):
            out.append(Finding("sudo", "a script of yours must not call sudo; run the privileged command and say it needs root"))
        out += _check_tests_cmds(cmds, skip)
        if "secret" not in skip:
            for cmd in cmds:
                out += _secret_findings_cmd(cmd)
    elif "secret" not in skip:
        for name, pat in SECRET_LITERALS:
            m = pat.search(text)
            if m:
                out.append(Finding("secret", f"{name}: `{m.group(0)[:40]}`"))
    if (is_python(path, text) or is_python(path, on_disk)) and "mutable-default" not in skip:
        hit = mutable_default(text)
        if hit:
            out.append(Finding("mutable default (B006)", f"`{hit}` -- use an immutable default or None"))
    return out


def _check_tests_cmds(cmds: list[SimpleCmd], skip: set[str]) -> list[Finding]:
    out: list[Finding] = []
    if "full-suite" not in skip and any(_is_full_suite(*effective_cmd(cmd.words)) for cmd in cmds):
        out.append(Finding("full suite", "run only the tests the change touches (`--run-tests <filter>` or `--changed`); "
                                         "the full suite is the deployment gate's -- `# gate:allow full-suite` only "
                                         "where the user asked for it"))
    if "load" not in skip and any(_is_burner(cmd, effective_cmd(cmd.words)[0]) or _is_suite_loop(cmd, *effective_cmd(cmd.words)) for cmd in cmds):
        out.append(Finding("load", "a CPU burner or the same tests in a loop load the user's machine: ask in chat first; "
                                   "after their yes, `# gate:allow load` in the command"))
    return out


def check_tests(text: str, skip: set[str]) -> list[Finding]:
    """A command, or a shell script the agent writes to run: the tests the change touches, never the whole
    suite (the deployment gate runs that), and no load on the machine unless the user said yes in chat."""
    cmds = [cmd for p in parse_shell(text) for cmd in p.cmds]
    return _check_tests_cmds(cmds, skip)


def check_bash(command: str) -> list[Finding]:
    """pre-bash: what a command the agent runs must not be."""
    pipelines = parse_shell(command)
    cmds = [cmd for p in pipelines for cmd in p.cmds]
    out: list[Finding] = _check_tests_cmds(cmds, allowed(command))
    if any(_is_sudo_cmd(*effective_cmd(cmd.words)) for cmd in cmds):
        out.append(Finding("sudo", "never run sudo; hand the command over, or write a rollout step"))
    if any(_is_forced_push(*effective_cmd(cmd.words)) for cmd in cmds):
        out.append(Finding("forced push", "a forced push only on the user's explicit instruction for that ref, in that turn"))
    for cmd in cmds:
        out += _secret_findings_cmd(cmd)
    if any(_pipeline_needs_capture(p) for p in pipelines):
        out.append(Finding("capture first", "a long command is captured to a file (`> file 2>&1` or `| tee file`) and read from there; never piped straight into tail/head/grep"))
    return out


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[a-z0-9]+")
_SETTING = re.compile(r"`?([a-zA-Z]+(?:\.[a-zA-Z]+){2,})`?")
_FILE_SUFFIX = re.compile(r"\.(md|markdown|py|sh|json|ya?ml|toml|txt|html|js|ts)$", re.I)


def markdown_repeats(text: str) -> list[str]:
    """CONCISE applied to the whole file: a sentence stated twice, or a
    setting-like token (a.b.c) named in more than one section, is reported."""
    out: list[str] = []
    seen: dict[str, int] = {}
    body = "\n".join(ln for ln in text.splitlines() if not ln.startswith(("#", "|", "    ")))
    for raw in _SENTENCE_END.split(body):
        words = _WORD.findall(raw.lower())
        if len(words) < 8:
            continue
        key = " ".join(words)
        seen[key] = seen.get(key, 0) + 1
    for key, n in seen.items():
        if n > 1:
            out.append(f"sentence stated {n} times: \"{key[:70]}...\"")
    section = "(top)"
    where: dict[str, set[str]] = {}
    for ln in text.splitlines():
        if ln.startswith("#"):
            section = ln.lstrip("# ").strip()
            continue
        for m in _SETTING.finditer(ln):
            if _FILE_SUFFIX.search(m.group(1)):
                continue  # a file name, not a setting
            where.setdefault(m.group(1), set()).add(section)
    for tok, secs in sorted(where.items()):
        if len(secs) > 1:
            out.append(f"`{tok}` named in {len(secs)} sections: {', '.join(sorted(secs))}")
    return out


def advisory_post_write(path: str) -> str:
    """post-write: run the linters that exist for this file; never refuse."""
    p = Path(path)
    if not p.exists():
        return ""
    text = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix.lower() in (".md", ".markdown"):
        reps = markdown_repeats(text)
        if reps:
            return f" >>> CONCISE check on {p.name} -- the whole file, not the paragraph just added:\n" + "\n".join(f"  {r}" for r in reps)
        return ""
    cmds: list[list[str]] = []
    if is_python(path, text):
        if shutil.which("ruff"):
            cmds.append(["ruff", "check", "--quiet", str(p)])
        if shutil.which("pyright"):
            cmds.append(["pyright", "--outputjson", str(p)])
    elif is_shell(path, text):
        m = SHEBANG_SHELL.match(text)
        dialect = m.group(2) if m else "sh"
        if shutil.which("shellcheck"):
            cmds.append(["shellcheck", "-s", "bash" if dialect == "zsh" else dialect, str(p)])
        if shutil.which(dialect):
            cmds.append([dialect, "-n", str(p)])
    lines: list[str] = []
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            lines.append(f" >>> {cmd[0]}: could not run ({e})")
            continue
        if r.returncode != 0:
            body = (r.stdout or r.stderr).strip()
            if cmd[0] == "pyright":
                body = _pyright_summary(body)
            lines.append(f" >>> {cmd[0]} on {p.name} [rc {r.returncode}]:\n{body}")
    return "\n".join(lines)


def _pyright_summary(output: str) -> str:
    try:
        data: dict[str, Any] = json.loads(output)
    except json.JSONDecodeError:
        return output[:2000]
    diags: list[dict[str, Any]] = data.get("generalDiagnostics", [])
    rows = [
        f"  {d.get('range', {}).get('start', {}).get('line', 0) + 1}: {d.get('severity')}: {d.get('message', '').splitlines()[0]}"
        for d in diags[:20]
    ]
    return "\n".join(rows) if rows else output[:500]


# --- hook plumbing ----------------------------------------------------------

def read_tool_call(stream: str) -> dict[str, Any]:
    try:
        data: Any = json.loads(stream or "{}")
    except json.JSONDecodeError as e:
        raise err("00001", f"hook input is not JSON: {e.msg}") from e
    if not isinstance(data, dict):
        raise err("00002", "hook input is not a JSON object")
    return data  # pyright: ignore[reportUnknownVariableType]


def refuse(findings: list[Finding], mode: str) -> int:
    if not findings:
        return 0
    print(f"REFUSED by gate {mode} -- {len(findings)} finding(s); each names the check:", file=sys.stderr)
    for f in findings:
        print(f"  [{f.check}] {f.what}", file=sys.stderr)
    return EXIT_REFUSE


def run_mode(mode: str, call: dict[str, Any]) -> int:
    tool_input: dict[str, Any] = call.get("tool_input") or {}
    if mode == "pre-write":
        path = str(tool_input.get("file_path", ""))
        text = str(tool_input.get("content", tool_input.get("new_string", "")))
        on_disk = ""
        if path and Path(path).is_file():
            on_disk = Path(path).read_text(encoding="utf-8", errors="replace")
        return refuse(check_write(path, text, on_disk), mode)
    if mode == "pre-bash":
        return refuse(check_bash(str(tool_input.get("command", ""))), mode)
    if mode == "post-write":
        out = advisory_post_write(str(tool_input.get("file_path", "")))
        if out:
            print(out)
        return 0
    raise err("00003", f"unknown mode {mode!r}; one of pre-write, pre-bash, post-write")


def build_id() -> str:
    return hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()[:12]


# --- tests -----------------------------------------------------------------
# gate:allow secret
# gate:allow mutable-default
# -- the fixtures below contain sample passwords and mutable defaults on purpose

def t_bsd_flags_in_shell_only() -> None:
    assert check_write("x.sh", "#!/bin/dash\nhead -5 f\n"), "head -5 in a shell file must be refused"
    assert not check_write("x.sh", "#!/bin/dash\nhead -n 5 f\n")
    assert not check_write("notes.md", "run head -5 f\n"), "prose is not a shell file"
    assert check_write("tool", "#!/usr/bin/env dash\nsed -r 's/a/b/' f\n")
    assert not check_write("tool", "#!/usr/bin/env dash\nsed -E 's/a/b/' f\n")


def t_sed_i_needs_a_suffix() -> None:
    # the real case (2026-12-20, retiring pre-write-edit-bsd-check.sh): it passed both gates;
    # BSD sed takes 's/a/b/' as the backup suffix and then x as the script
    assert check_write("x.sh", "#!/bin/dash\nsed -i 's/a/b/' x\n"), "GNU's bare -i"
    assert check_write("x.sh", "#!/bin/dash\nsed -ni 's/a/b/p' x\n"), "-i last in a cluster"
    assert check_write("x.sh", "#!/bin/dash\nsed -i -e 's/a/b/' x\n"), "an option taken as the suffix"
    assert check_write("x.sh", "#!/bin/dash\nsed -e 's/a/b/' -i x\n"), "the file taken as the suffix"
    assert not check_write("x.sh", "#!/bin/dash\nsed -i '' 's/a/b/' x\n")
    assert not check_write("x.sh", '#!/bin/dash\nsed -i "" -e "s/a/b/" "$f"\n')
    assert not check_write("x.sh", "#!/bin/dash\nsed -i.bak 's/a/b/' x\n")
    assert not check_write("x.sh", "#!/bin/dash\nsed -i .bak 's/a/b/' x\n"), "a separate suffix BSD reads"
    assert not check_write("x.sh", "#!/bin/dash\nsed -n 's/-i/x/p' f\n"), "-i inside the script"


def t_find_newer_epoch_is_gnu_only() -> None:
    # BSD find: "Can't parse date/time: @1796037337", rc 1 -- a date it parses, an epoch it does not
    assert check_write("cmd.sh", '#!/bin/dash\nfind "$dir" -type f -newermt @1796037337\n'), "an epoch after -newermt"
    assert check_write("cmd.sh", '#!/bin/dash\nfind "$dir" -newermt "@$since" -print\n'), "the epoch in a variable"
    assert check_write("cmd.sh", "#!/bin/dash\nfind . -name '*.log' -newerat '@1796037337'\n"), "every -newerXt"
    assert not check_write("cmd.sh", '#!/bin/dash\ntouch -t 202611301200 "$ref"\nfind "$dir" -newer "$ref"\n')
    assert not check_write("cmd.sh", "#!/bin/dash\nfind . -newermt '2026-11-30 12:00:00'\n"), "a date BSD find parses"
    assert not check_write("cmd.sh", '#!/bin/dash\nfind . -name x | grep -e "-newermt @"\n'), "another command's words"


def t_allow_token_exempts_one_check() -> None:
    fixture = "# gate:allow secret\nSAMPLE = \"password = 'hunter22'\"\n"
    assert not check_write("test_x.py", fixture)
    assert check_write("test_x.py", fixture + "def f(a=[]): pass\n"), "other checks still apply"
    assert check_write("test_x.py", "SAMPLE = \"password = 'hunter22'\"\n"), "no token, no exemption"
    # an Edit's fragment carries no token: it is read from the file on disk
    assert not check_write("test_x.py", "X = \"password = 'hunter22'\"\n", on_disk="# gate:allow secret\n")


def t_secret_literals_refused_anywhere() -> None:
    assert check_write("run.sh", "mysql -u root -p'hunter22' db\n")
    assert check_write("conf.py", "password = 'hunter22'\n")
    assert check_bash("curl https://u:secretpw@host/x")
    assert not check_bash("read -rs PW; printf '%s' \"$PW\" | tool --stdin-pass")
    assert not check_write("conf.py", "password = os.environ['PW']\n")


def t_secret_is_a_literal_on_a_password_flag() -> None:
    # the real lines, each an Edit of a dash script that was refused (sh/my-bb, 2026-11-28)
    assert not check_write("my-bb", '#!/bin/dash\nmkdir -p "$WINDOW_DIR"\n'), "-p is mkdir's, and a variable is no literal"
    assert not check_write("my-bb", '#!/bin/dash\n[ -w "$_iw_logdir" ] || err 00012 "log folder not writable"\n'), "-w is test's"
    assert not check_bash('cp -p "report.txt" /tmp/'), "-p is cp's, whatever is quoted after it"
    assert not check_bash('tool --password "$PW"'), "a quoted variable is no literal"
    assert not check_write("run.sh", 'PASSWORD="$1"\n')
    assert check_bash('mysql -p"secret" db'), "mysql's -p takes the password"
    assert check_bash("sshpass -p 'hunter22' ssh host")
    assert check_bash("security add-generic-password -a me -s svc -w 'hunter22'")
    assert check_bash("tool --password 'hunter22'")
    assert check_bash("tool --password='hunter22'")


def t_loop_over_different_filters_is_no_load() -> None:
    def load(script: str) -> bool:
        return any(f.check == "load" for f in check_write("run.sh", "#!/bin/dash\n" + script))

    # the real case (sh/my-bb, 2026-11-28): five filtered runs, no repeat, no full suite
    per_filter = 'for f in window conditions agent healthy version; do\n  ./my-bb --run-tests "$f" > "/tmp/bb-$f.log" 2>&1\ndone\n'
    assert not check_write("run.sh", "#!/bin/dash\n" + per_filter), "one run per different filter"
    assert load('for i in 1 2 3; do\n  ./my-bb --run-tests window > "/tmp/bb-$i.log" 2>&1\ndone\n'), "one filter, repeated"
    assert load('for f in window window window; do\n  ./my-bb --run-tests "$f" > /tmp/bb.log 2>&1\ndone\n'), "the same word again"
    assert load('for f in $FILTERS; do\n  ./my-bb --run-tests "$f" > /tmp/bb.log 2>&1\ndone\n'), "words nobody can read here"
    assert load('while :; do\n  ./my-bb --run-tests "$f" > /tmp/bb.log 2>&1\ndone\n')
    around = 'for d in a b; do mkdir "$d"; done\n./my-bb --run-tests window > /tmp/bb.log 2>&1\nfor d in a b; do rmdir "$d"; done\n'
    assert not load(around), "a suite between two loops runs once"
    assert load('until ./my-bb --run-tests window > /tmp/bb.log 2>&1; do :; done\n'), "a retry loop: the suite is its condition"
    assert load('for d in a b; do mkdir "$d"; done\nwhile :; do ./my-bb --run-tests window > /tmp/bb.log 2>&1; done\n')


def t_mutable_default_python_only() -> None:
    assert check_write("a.py", "def f(x, items=[]):\n    pass\n")
    assert check_write("a.py", "def f(x: int, m: dict[str, int] = {}) -> None: ...\n")
    assert not check_write("a.py", "def f(x, items=()):\n    pass\n")
    assert not check_write("a.sh", "def f(x, items=[]):\n")
    # the false positive the gate once raised against its own source
    assert not check_write("a.py", 'def g(text: str) -> list[str]:\n    """doc"""\n    out: list[str] = []\n    return out\n')
    assert check_write("a.py", "def h(a: dict[str, int] = {}, b=(1,)) -> None:\n    x = []\n")


def t_sudo_and_forced_push() -> None:
    assert check_bash("sudo chmod 750 x")
    assert check_bash("git push --force origin main")
    assert check_bash("git push origin +main")
    assert check_bash("git push -f")
    assert not check_bash("git push origin HEAD")
    assert not check_bash("echo pseudocode")
    assert not check_bash("git log --format=%f")


def t_long_command_needs_capture() -> None:
    assert check_bash("./tool --run-tests x 2>&1 | tail -n 2")
    assert not check_bash("./tool --run-tests x > /tmp/t.log 2>&1; tail -n 2 /tmp/t.log")
    assert not check_bash("./tool --run-tests x 2>&1 | tee /tmp/t.log | tail -n 2")
    assert not check_bash("ls | head -n 3")


def t_tests_at_the_right_size() -> None:
    full = "full suite"
    assert any(f.check == full for f in check_bash("./tool --run-tests > /tmp/t.log 2>&1")), "no filter: refused"
    assert any(f.check == full for f in check_bash("./tool --run-tests"))
    assert any(f.check == full for f in check_bash("./tool --run-tests 2>&1 | tee /tmp/t.log"))
    assert any(f.check == full for f in check_bash("./tool --run-tests -V > /tmp/t.log"))
    assert not check_bash('./tool --run-tests "a stale lock" > /tmp/t.log 2>&1')
    assert not check_bash("./tool --run-tests --changed > /tmp/t.log 2>&1"), "--changed is a filter"
    assert not check_bash("./tool --run-tests --titles /tmp/t.txt > /tmp/t.log 2>&1"), "--titles runs the listed"
    assert not check_bash("./tool --run-tests --list > /tmp/t.log 2>&1"), "--list runs no test"
    assert any(f.check == full for f in check_bash("./tool --run-tests --listing > /tmp/t.log")), "a word, not a prefix"
    assert not check_bash("./tool --run-tests > /tmp/t.log 2>&1 # gate:allow full-suite"), "asked for"
    assert not check_bash("git commit -m 'Test: --run-tests filtered, 8 passed'"), "prose naming the flag"
    loop = "#!/bin/dash\nk=1\nwhile [ $k -le 3 ]; do\n  ./tool --run-tests 'x' > /tmp/$k.log 2>&1\n  k=$((k + 1))\ndone\n"
    assert any(f.check == "load" for f in check_write("load.sh", loop)), "a suite in a loop, in a script"
    assert any(f.check == "load" for f in check_write("load.sh", "#!/bin/dash\nyes > /dev/null &\n")), "a burner"
    assert any(f.check == "load" for f in check_bash("for i in 1 2 3; do ./tool --run-tests x > /tmp/$i; done"))
    assert not check_write("load.sh", "# gate:allow load\n" + loop), "after the user's yes"
    assert not check_bash("yes | ./tool --install"), "yes answering prompts is no burner"
    assert not check_write("notes.md", loop.split("\n", 1)[1]), "prose is not a script"


def t_empty_filter_is_the_full_suite() -> None:
    full = "full suite"
    # the real case (the Claude Code proof run, 2026-12-20): an empty filter ran every test, unrefused
    assert any(f.check == full for f in check_bash("python3 rec.py --run-tests ''")), "'' matches every test"
    assert any(f.check == full for f in check_bash('python3 rec.py --run-tests "" > /tmp/t.log 2>&1'))
    assert any(f.check == full for f in check_bash("python3 rec.py --run-tests= > /tmp/t.log 2>&1")), "= form, empty"
    assert not check_bash("python3 rec.py --run-tests=normalize > /tmp/t.log 2>&1"), "= form, a filter"
    assert not check_bash("python3 rec.py --run-tests normalize > /tmp/t.log 2>&1")


def t_hook_input_parsing() -> None:
    assert read_tool_call("") == {}
    call = read_tool_call('{"tool_name":"Write","tool_input":{"file_path":"a.sh","content":"head -3 f"}}')
    assert run_mode("pre-write", call) == EXIT_REFUSE
    call = read_tool_call('{"tool_name":"Bash","tool_input":{"command":"ls"}}')
    assert run_mode("pre-bash", call) == 0
    try:
        read_tool_call("[1,2]")
    except Err as e:
        assert e.code == "00002"
    else:
        raise AssertionError("array accepted")


def t_markdown_repeats_whole_file() -> None:
    s = "The setting is added to the user profile so that every workspace sees the rules."
    doc = f"# A\n\n{s}\n\n## B\n\nUse `chat.instructions.locations` here.\n\n## C\n\n{s}\n\nSet `chat.instructions.locations` again.\n"
    reps = markdown_repeats(doc)
    assert any(r.startswith("sentence stated 2 times") for r in reps), reps
    assert any("named in 2 sections" in r for r in reps), reps
    assert not markdown_repeats("# A\n\nOne short line.\n\n## B\n\nAnother different sentence with enough words in it.\n")
    assert not markdown_repeats("# A\n\n| x | y |\n| x | y |\n"), "tables are not prose"
    assert not markdown_repeats("# A\n\nSee `python.instructions.md`.\n\n## B\n\nAlso `python.instructions.md`.\n"), "a file name is not a setting"


def t_calls_not_data_and_mytm_session() -> None:
    # my-tm session calls (2026-11-12) and equivalent data/comment/heredoc cases must pass
    assert not check_write("my-tm.sh", '#!/bin/dash\nplutil -p "$_sp/backup_manifest.plist"\ntmutil addexclusion -p "$CACHE_DIR"\nps -p "$2"\n')
    assert not check_bash('plutil -p "/Library/Preferences/com.apple.TimeMachine.plist"')
    assert not check_write("check.sh", '#!/bin/sh\ngrep -q "# must run sudo as root" /etc/conf\n')
    assert not check_write("check.sh", '#!/bin/sh\nsed -n "/# sudo /p" /etc/conf\nawk "/# sudo / {print}" /etc/conf\n')
    assert not check_write("my-tm.sh", '#!/bin/dash\n## under sudo this belongs to the user\nerr "$1 needs root: re-run with sudo."\n')
    assert not check_bash('grep -q "# run sudo here" /etc/conf')
    assert not check_bash('grep "sshpass -p \'hunter22\'" script.sh')
    assert not check_bash("command -v sudo")
    assert not check_bash('git commit -m "avoid sudo, git push --force, and --run-tests"')
    assert not check_bash('echo "never run ./tool --run-tests"')
    assert not check_write("my-tm.sh", '#!/bin/dash\ncase "${CMD:-}" in\n\t--run-tests) run_tests "$@" ;;\nesac\n')
    assert not check_write("my-tm.sh", '\t\t--run-tests) run_tests "$@" ;;\n', on_disk="#!/bin/dash\n")
    assert not check_write("my-tm.sh", '#!/bin/dash\nawk \'while (match(f, /--[a-z]+/)) {}\' x\n./my-tm.sh --run-tests foo\n')
    assert not check_write("cmd.sh", '#!/bin/dash\nfind . -name x && grep -e "-newermt @" f\ndate -f"%Y-%m-%d" 2026-11-30 +%s\n')
    assert not check_write("TODO.local.md", 'a `mkdir -p "$dir"`, `cp -p "$f"`, `plutil -p "$plist"`, `grep -q "run sudo here" "$f"`\n')
    heredoc_mem = "cat <<'EOF' > /tmp/memory.md\nmkdir -p \"/tmp/x\"\nsudo rm -rf /\n./my-tm.sh --run-tests\nsshpass -p 'hunter22' ssh host\nEOF\n"
    assert not check_bash(heredoc_mem), "heredoc writing data must not be read as shell calls"
    assert not check_bash("ls # sudo git push --force --run-tests"), "comment is not a call"

    # Real calls must still be refused
    assert any(f.check == "full suite" for f in check_bash("./my-tm.sh --run-tests"))
    assert any(f.check == "full suite" for f in check_bash("TESTS_JOBS=4 ./my-tm.sh --run-tests"))
    assert any(f.check == "full suite" for f in check_bash("./my-tm.sh --run-tests # comment"))
    assert any(f.check == "full suite" for f in check_bash("./my-tm.sh --run-tests </dev/null"))
    assert any(f.check == "full suite" for f in check_bash("sh -c './my-tm.sh --run-tests'"))
    assert any(f.check == "full suite" for f in check_write("run.sh", "#!/bin/dash\n./my-tm.sh --run-tests\n"))
    assert any(f.check == "sudo" for f in check_bash("if sudo -n true; then echo ok; fi"))
    assert any(f.check == "sudo" for f in check_bash("FOO=1 sudo ls"))
    assert any(f.check == "sudo" for f in check_bash("sh -c 'sudo chmod 750 x'"))
    assert any(f.check == "sudo" for f in check_bash("x=$(sudo id)"))
    assert any(f.check == "sudo" for f in check_write("check.sh", "#!/bin/sh\nsudo chmod 750 /etc/foo\n"))
    assert any(f.check == "sudo" for f in check_bash("sh <<'EOF'\nsudo id\nEOF\n"))


def t_written_by_file_refuses_a_hand_edit() -> None:
    # the real case (2026-11-22): entries added to a TODO.local.md by hand, without the
    # [stamp] its one writer gives them; the file names that writer on a line of its own
    owner = "my-ai w add|start|wait|done|drop|rewrite"
    todo = (f"<!-- gate:written-by {owner} -->\n# TODO -- my-plex\n\n"
            "- A OPEN reencode the 4K titles [2026-11-21_1802.11]\n")
    hand = "- B OPEN check the new ffmpeg flags\n"
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "TODO.local.md"
        p.write_text(todo, encoding="utf-8")
        for tool, key, text in (("Edit", "new_string", hand), ("Write", "content", todo + hand)):
            call = {"tool_name": tool, "tool_input": {"file_path": str(p), key: text}}
            real, sys.stderr = sys.stderr, io.StringIO()
            try:
                rc = run_mode("pre-write", call)
                said = sys.stderr.getvalue()
            finally:
                sys.stderr = real
            assert rc == EXIT_REFUSE, f"{tool} of a written-by file must be refused"
            assert owner in said, f"the refusal names the writer: {said!r}"
        p.write_text(todo.split("\n", 1)[1], encoding="utf-8")
        assert run_mode("pre-write", {"tool_input": {"file_path": str(p), "new_string": hand}}) == 0, \
            "a TODO.local.md naming no writer is anyone's"
    assert check_write("new/TODO.local.md", todo + hand), "a Write creating one by hand"
    assert not check_write("gate.py", f'X = "<!-- gate:written-by {owner} -->"\n'), "quoting the marker owns nothing"
    assert not check_write("README.md", f"    <!-- gate:written-by {owner} -->\n"), "an indented example owns nothing"


def t_post_write_is_advisory() -> None:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "bad.sh"
        p.write_text("#!/bin/dash\nif [ $x = 1 ]; then echo $y fi\n", encoding="utf-8")
        call = {"tool_input": {"file_path": str(p)}}
        assert run_mode("post-write", call) == 0, "advisory never refuses"


TESTS: list[tuple[str, Callable[[], None]]] = [
    ("bsd flags in shell only", t_bsd_flags_in_shell_only),
    ("sed -i needs a suffix", t_sed_i_needs_a_suffix),
    ("find newer epoch is gnu only", t_find_newer_epoch_is_gnu_only),
    ("allow token exempts one check", t_allow_token_exempts_one_check),
    ("secret literals refused anywhere", t_secret_literals_refused_anywhere),
    ("secret is a literal on a password flag", t_secret_is_a_literal_on_a_password_flag),
    ("loop over different filters is no load", t_loop_over_different_filters_is_no_load),
    ("mutable default python only", t_mutable_default_python_only),
    ("sudo and forced push", t_sudo_and_forced_push),
    ("long command needs capture", t_long_command_needs_capture),
    ("tests at the right size", t_tests_at_the_right_size),
    ("empty filter is the full suite", t_empty_filter_is_the_full_suite),
    ("hook input parsing", t_hook_input_parsing),
    ("markdown repeats whole file", t_markdown_repeats_whole_file),
    ("calls not data and my-tm session", t_calls_not_data_and_mytm_session),
    ("written-by file refuses a hand edit", t_written_by_file_refuses_a_hand_edit),
    ("post-write is advisory", t_post_write_is_advisory),
]


def run_tests(filt: str | None) -> int:
    defined = sorted(n for n in globals() if n.startswith("t_"))
    listed = sorted(f.__name__ for _, f in TESTS)
    if defined != listed:
        print(f"not ok 0 - test list incomplete: {sorted(set(defined) ^ set(listed))}")
        return 1
    chosen = [(t, f) for t, f in TESTS if not filt or filt in t]
    print(f"1..{len(chosen)}")
    failed = 0
    for k, (title, fn) in enumerate(chosen, 1):
        try:
            # the refusals print to stderr; silence them inside the suite
            real = sys.stderr
            sys.stderr = open(tempfile.gettempdir() + "/gate-test.err", "w", encoding="utf-8")
            try:
                fn()
            finally:
                sys.stderr.close()
                sys.stderr = real
            print(f"ok {k} - {title}")
        except Exception as e:  # noqa: BLE001 -- a runner reports
            failed += 1
            print(f"not ok {k} - {title}: {e!r}")
    return 1 if failed else 0


# --- main ------------------------------------------------------------------

def main(argv: list[str]) -> int:
    if "--version" in argv:
        print(f"gate.py {VERSION} (build {build_id()})")
        return 0
    if "--run-tests" in argv:
        i = argv.index("--run-tests")
        filt = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("-") else None
        return run_tests(filt)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip().split("\n\n", 1)[0] if __doc__ else "")
        print("\nusage: gate.py [-h] [--version] [--run-tests [FILTER]] <pre-write|pre-bash|post-write>")
        return 0 if argv else 1
    return run_mode(argv[0], read_tool_call(sys.stdin.read()))


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print("gate.py: interrupted (Ctrl-C) -- the tool call was not judged; nothing was changed", file=sys.stderr)
        sys.exit(EXIT_INTERRUPT)
    except Err as e:
        print(f"ERROR {e.code} [{e.exit_code}]: {e.text}", file=sys.stderr)
        sys.exit(e.exit_code)
    except Exception:  # noqa: BLE001 -- one line + a trace file, never a stack on screen
        trace = Path(tempfile.gettempdir()) / "gate.trace"
        trace.write_text(traceback.format_exc(), encoding="utf-8")
        print(f"ERROR 00004 [{EXIT_SOFTWARE}]: unexpected failure in the gate -- trace in {trace}; the tool call was NOT refused", file=sys.stderr)
        sys.exit(0)
