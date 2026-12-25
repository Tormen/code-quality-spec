#!/usr/bin/env python3
"""Refuse a change whose tests were written or loosened by the same hand as its code.

usage: check-hands [-h] [--version] --base <commit> --me <hand>
                   [--role <tests|build>] [--withdrawn <title>]...
                   [--rename <old>=<new>]... [--test-names <re>] [<file>...]

One file of pure functions (plus this CLI), standard library and git only,
Python 3.9+. Runs standalone outside any repository wrapper.

Exit status: 0 passes, 1 refused, 2 usage or git error.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import fnmatch
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import tokenize
import traceback
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast

VERSION = "0.1"
EXIT_REFUSED = 1
EXIT_USAGE = 2
EXIT_SOFTWARE = 70
EXIT_INTERRUPT = 130

Hand = str
WorkKind = Literal["rule", "code", "tests", "docs"]
Role = Literal["tests", "build", ""]

DEFAULT_TEST_NAMES = re.compile(r"^(?:t_|test_|Test)")
DOC_SUFFIXES = (".md", ".rst", ".txt", ".adoc")
PLAIN_MODES = frozenset({"100644", "100755"})
NON_PY_TEST_DEF = re.compile(
    r"^\s*(?:(?:function\s+)?(?:run_tests|t_[A-Za-z0-9_]+|test_[A-Za-z0-9_]+)\s*\(\s*\)\s*\{|"
    r"(?:func|fn)\s+(?:Test[A-Za-z0-9_]+|test_[A-Za-z0-9_]+)\s*\()"
)


class Err(Exception):
    """A failure with its code: ERROR <code> [<exit>]: <text>."""

    def __init__(self, code: str, text: str, exit_code: int = EXIT_USAGE) -> None:
        super().__init__(text)
        self.code = code
        self.text = text
        self.exit_code = exit_code


class RevertError(ValueError):
    """Raised by reverted_by when AFTER is not the exact reverse of FROZEN."""


def err(code: str, text: str, exit_code: int = EXIT_USAGE) -> Err:
    """The one way to fail: a unique code per source line, for grep."""
    return Err(code, text, exit_code)


# ------------------------------------------------------------------ data types

@dataclass(frozen=True)
class Entry:
    """One file entry as Git stores it: mode and exact bytes."""

    mode: str
    data: bytes


Files = dict[str, Entry]


@dataclass(frozen=True)
class PathRules:
    """Folder rules for sorting paths into rule, docs, tests and code."""

    rule_patterns: tuple[str, ...] = ()
    filings: tuple[str, ...] = ()
    copy_files: frozenset[str] = frozenset()
    door_docs_check: Callable[[str, str, str], bool] | None = None


@dataclass(frozen=True)
class Bound:
    """Tests, test helpers/fixtures/registrations and files currently bound."""

    tests: frozenset[str] = frozenset()
    units: frozenset[str] = frozenset()
    files: frozenset[str] = frozenset()


@dataclass(frozen=True)
class HandRights:
    """What this hand is allowed to do on this patch."""

    role: Role = ""
    withdrawn: frozenset[str] = frozenset()
    renames: dict[str, str] = field(default_factory=dict)
    build_follows: bool = False
    doors: frozenset[str] = frozenset()
    rules: PathRules = field(default_factory=PathRules)


@dataclass(frozen=True)
class Inseparable:
    """Returned by without_fix when a later patch overlaps the reversed lines."""

    patch_index: int
    path: str
    lines: tuple[int, ...]
    reason: str


@dataclass(frozen=True)
class SkeletonMark:
    """Parsed @skeleton(of, by=..., replaces=...) decorator."""

    of: str
    by: str
    replaces: str
    lineno: int
    end_lineno: int


@dataclass(frozen=True)
class PyUnit:
    """One top-level Python statement classified for two-hands checking."""

    name: str
    kind: Literal["test", "test_helper", "registration", "stub", "code", "meta"]
    lineno: int
    end_lineno: int
    raw: str
    without_skeleton: str
    marks: tuple[SkeletonMark, ...]
    params: tuple[str, ...]
    used_names: frozenset[str]
    body_raw: str


# ---------------------------------------------------------- path classification

def _norm_path(path: str) -> str:
    p = path.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def _matches_pattern(path: str, pattern: str) -> bool:
    norm = _norm_path(path)
    pat = _norm_path(pattern)
    if "/" not in pat:
        return fnmatch.fnmatch(norm.rsplit("/", 1)[-1], pat) or fnmatch.fnmatch(norm, pat)
    if "**" in pat:
        regex = re.escape(pat).replace(r"\*\*/", "(?:.+/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
        return re.fullmatch(regex, norm) is not None
    return fnmatch.fnmatch(norm, pat)


def _is_filing(path: str, rules: PathRules) -> bool:
    return any(_matches_pattern(path, pat) for pat in rules.filings)


def kind_of(path: str, rules: PathRules) -> WorkKind:
    """Sort PATH into rule, docs, tests or code. Rule patterns win first, then
    filings (as docs, whatever their suffix), then docs/tests/code by path."""
    norm = _norm_path(path)
    if any(_matches_pattern(norm, pat) for pat in rules.rule_patterns):
        return "rule"
    if _is_filing(norm, rules):
        return "docs"
    parts = norm.split("/")
    dirs, name = parts[:-1], parts[-1]
    if name.lower().endswith(DOC_SUFFIXES) or name.upper().startswith("README") or bool({"doc", "docs"} & set(dirs)):
        return "docs"
    if bool({"test", "tests"} & set(dirs)) or name.startswith("test_") or re.search(r"[._]test\.[^.]+$", name):
        return "tests"
    return "code"


def _is_python_entry(path: str, entry: Entry) -> bool:
    if path.endswith(".py"):
        return True
    first = entry.data.splitlines()[:1]
    return bool(first and first[0].startswith(b"#!") and b"python" in first[0].lower())


def _decode_text(data: bytes) -> str | None:
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def unreadable_mixed_files(files: Files, rules: PathRules, tests: re.Pattern[str]) -> list[str]:
    """Non-Python code files that hold embedded tests alongside product code,
    which check-hands cannot split safely."""
    out: list[str] = []
    for path, entry in sorted(files.items()):
        if entry.mode not in PLAIN_MODES or kind_of(path, rules) != "code" or _is_python_entry(path, entry):
            continue
        text = _decode_text(entry.data)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            m = NON_PY_TEST_DEF.match(line)
            if m:
                out.append(f"{path}:{lineno}: non-Python code file embeds tests ({line.strip()})")
                break
            m2 = re.match(r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)\s*\{", line)
            if m2 and tests.match(m2.group(1)):
                out.append(f"{path}:{lineno}: non-Python code file embeds tests ({m2.group(1)})")
                break
    return out


# --------------------------------------------------------------- Python AST

def _const_str(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _parse_skeleton_decorator(dec: ast.expr) -> SkeletonMark | None:
    if not isinstance(dec, ast.Call):
        return None
    func = dec.func
    fname = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
    if fname != "skeleton":
        return None
    of = _const_str(dec.args[0]) if dec.args else ""
    by = _const_str(dec.args[1]) if len(dec.args) > 1 else ""
    replaces = _const_str(dec.args[2]) if len(dec.args) > 2 else ""
    for kw in dec.keywords:
        val = _const_str(kw.value)
        if val is None:
            continue
        if kw.arg == "of":
            of = val
        elif kw.arg == "by":
            by = val
        elif kw.arg == "replaces":
            replaces = val
    end = dec.end_lineno if dec.end_lineno is not None else dec.lineno
    return SkeletonMark(of or "", by or "", replaces or "", dec.lineno, end)


def _fn_marks(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[SkeletonMark]:
    marks: list[SkeletonMark] = []
    for dec in node.decorator_list:
        m = _parse_skeleton_decorator(dec)
        if m is not None:
            marks.append(m)
    return marks


def _is_stub_body(body: Sequence[ast.stmt]) -> bool:
    stmts = list(body)
    if stmts and isinstance(stmts[0], ast.Expr) and _const_str(stmts[0].value) is not None:
        stmts = stmts[1:]
    if len(stmts) != 1 or not isinstance(stmts[0], ast.Raise):
        return False
    exc = stmts[0].exc
    if isinstance(exc, ast.Name):
        return exc.id == "NotImplementedError"
    if isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name):
        return exc.func.id == "NotImplementedError"
    return False


def _fn_params(args: ast.arguments) -> tuple[str, ...]:
    names = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
    if args.vararg is not None:
        names.append(args.vararg.arg)
    if args.kwarg is not None:
        names.append(args.kwarg.arg)
    return tuple(names)


def _loaded_names(node: ast.AST) -> frozenset[str]:
    return frozenset(n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load))


def _slice_lines(lines: Sequence[str], start: int, end: int) -> str:
    return "\n".join(lines[start - 1:end])


def _strip_marks(lines: Sequence[str], start: int, end: int, marks: Sequence[SkeletonMark]) -> str:
    skip: set[int] = set()
    for m in marks:
        skip.update(range(m.lineno, m.end_lineno + 1))
    return "\n".join(lines[i - 1] for i in range(start, end + 1) if i not in skip)


def _stmt_name(stmt: ast.stmt, idx: int) -> str:
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return stmt.name
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        return stmt.targets[0].id
    if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
        return stmt.target.id
    return f"<stmt#{idx}>"


def _is_testcase_class(node: ast.ClassDef) -> bool:
    for base in node.bases:
        if isinstance(base, ast.Name) and base.id == "TestCase":
            return True
        if isinstance(base, ast.Attribute) and base.attr == "TestCase":
            return True
    return False


HELPER_PREFIX = re.compile(r"^(?:mk(?:_|$)|make_|mock_|fake_|stub_|fixture|helper_|assert_|same$|Place$)")


def _is_main_guard(stmt: ast.stmt) -> bool:
    if not isinstance(stmt, ast.If):
        return False
    test = stmt.test
    if isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == "__name__":
        return any(isinstance(c, ast.Constant) and c.value == "__main__" for c in test.comparators)
    return False


def _has_assert(stmt: ast.stmt) -> bool:
    return any(isinstance(n, ast.Assert) for n in ast.walk(stmt))


def _parse_py_units(source: str, file_kind: WorkKind, tests: re.Pattern[str]) -> list[PyUnit]:
    """Parse Python SOURCE and classify every top-level unit (expanding
    TestCase class methods so each method's @skeleton is seen individually)."""
    tree = ast.parse(source)
    lines = source.splitlines()
    raw_items: list[tuple[str, ast.stmt, int, int, list[SkeletonMark]]] = []
    for idx, stmt in enumerate(tree.body):
        start = stmt.lineno
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and stmt.decorator_list:
            start = min(d.lineno for d in stmt.decorator_list)
        end = stmt.end_lineno if stmt.end_lineno is not None else stmt.lineno
        marks: list[SkeletonMark] = []
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            marks = _fn_marks(stmt)
        elif isinstance(stmt, ast.ClassDef) and _is_testcase_class(stmt):
            for sub in stmt.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    m_start = min([sub.lineno, *(d.lineno for d in sub.decorator_list)])
                    m_end = sub.end_lineno if sub.end_lineno is not None else sub.lineno
                    raw_items.append((f"{stmt.name}.{sub.name}", sub, m_start, m_end, _fn_marks(sub)))
            continue
        raw_items.append((_stmt_name(stmt, idx), stmt, start, end, marks))

    direct_tests: set[str] = set()
    stubs: set[str] = set()
    metas: set[str] = set()
    registrations: set[str] = set()
    refs: dict[str, frozenset[str]] = {}
    stmts_by_name: dict[str, ast.stmt] = {}

    for name, stmt, _, _, marks in raw_items:
        refs[name] = _loaded_names(stmt)
        stmts_by_name[name] = stmt
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            metas.add(name)
        elif isinstance(stmt, ast.Expr) and _const_str(stmt.value) is not None:
            metas.add(name)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            short = name.rsplit(".", 1)[-1]
            if marks or tests.match(short) or "." in name:
                direct_tests.add(name)
            elif _is_stub_body(stmt.body):
                stubs.add(name)
        elif isinstance(stmt, ast.ClassDef):
            if tests.match(name) or _is_testcase_class(stmt):
                direct_tests.add(name)

    # Identify registrations (top-level assignments referencing direct tests, e.g. TESTS = [...]).
    short_tests = {t.rsplit(".", 1)[-1] for t in direct_tests}
    for name, stmt, _, _, _ in raw_items:
        if name in direct_tests or name in stubs or name in metas:
            continue
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            if name == "TESTS" or bool(refs[name] & (direct_tests | short_tests)):
                registrations.add(name)

    def closure(seeds: Iterable[str]) -> set[str]:
        seen: set[str] = set(seeds)
        stack = list(seeds)
        while stack:
            cur = stack.pop()
            for dep in refs.get(cur, ()):
                if dep in refs and dep not in seen:
                    seen.add(dep)
                    stack.append(dep)
        return seen

    if file_kind == "tests":
        test_helpers = {name for name, *_ in raw_items if name not in direct_tests and name not in registrations
                        and name not in stubs and name not in metas}
    else:
        all_non_test = {name for name, *_ in raw_items
                        if name not in direct_tests and name not in registrations and name not in stubs
                        and name not in metas}
        called_by_tests = closure(direct_tests | registrations) - direct_tests - registrations
        entry_points = {
            name for name, stmt, *_ in raw_items
            if name in all_non_test and (name == "main" or _is_main_guard(stmt))
        }
        if entry_points:
            used_by_entry = closure(entry_points)
            test_helpers = (called_by_tests & all_non_test) - used_by_entry
        else:
            # Library module with inline tests: test-only helpers (by AST/name cues)
            # and data fixtures referenced only by tests/helpers.
            helpers: set[str] = {
                name for name in (called_by_tests & all_non_test)
                if HELPER_PREFIX.match(name)
                or (isinstance(stmts_by_name[name], (ast.FunctionDef, ast.AsyncFunctionDef))
                    and _has_assert(stmts_by_name[name]))
            }
            changed = True
            while changed:
                changed = False
                prod_defs = all_non_test - helpers
                used_by_prod = closure(prod_defs) - prod_defs
                for name in list(called_by_tests & prod_defs):
                    stmt = stmts_by_name[name]
                    if isinstance(stmt, (ast.Assign, ast.AnnAssign)) and name not in used_by_prod:
                        helpers.add(name)
                        changed = True
            test_helpers = helpers

    units: list[PyUnit] = []
    for name, stmt, start, end, marks in raw_items:
        kind: Literal["test", "test_helper", "registration", "stub", "code", "meta"]
        if name in direct_tests:
            kind = "test"
        elif name in registrations:
            kind = "registration"
        elif name in stubs:
            kind = "stub"
        elif name in metas:
            kind = "meta"
        elif name in test_helpers:
            kind = "test_helper"
        else:
            kind = "code"
        raw = _slice_lines(lines, start, end)
        no_skel = _strip_marks(lines, start, end, marks)
        params: tuple[str, ...] = ()
        used: frozenset[str] = frozenset()
        body_raw = raw
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            params = _fn_params(stmt.args)
            body_nodes = stmt.body
            if body_nodes:
                b_start = body_nodes[0].lineno
                b_end = body_nodes[-1].end_lineno or body_nodes[-1].lineno
                body_raw = _slice_lines(lines, b_start, b_end)
                used = frozenset(n.id for b in body_nodes for n in ast.walk(b)
                                 if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load))
        units.append(PyUnit(name, kind, start, end, raw, no_skel, tuple(marks), params, used, body_raw))
    return units


def _registration_entries(unit: PyUnit) -> list[str]:
    """Names referenced inside a registration assignment (e.g. TESTS = [...])."""
    try:
        tree = ast.parse(unit.raw)
    except SyntaxError:
        return []
    return sorted(_loaded_names(tree))


def _registration_without(unit: PyUnit, removed: set[str]) -> str:
    """Normalize a registration list with REMOVED test function entries dropped,
    so we can verify ONLY the exact retired test left TESTS."""
    try:
        tree = ast.parse(unit.raw)
    except SyntaxError:
        return unit.raw
    if not tree.body:
        return unit.raw
    stmt = tree.body[0]
    val: ast.expr | None = None
    if isinstance(stmt, ast.Assign):
        val = stmt.value
    elif isinstance(stmt, ast.AnnAssign):
        val = stmt.value
    if not isinstance(val, (ast.List, ast.Tuple)):
        return unit.raw
    kept = [elt for elt in val.elts if not (_loaded_names(elt) & removed)]
    return ast.dump(ast.List(elts=kept, ctx=ast.Load()))


# -------------------------------------------------------------- renamed_back

def _is_exception_class(node: ast.ClassDef) -> bool:
    for base in node.bases:
        bname = base.id if isinstance(base, ast.Name) else base.attr if isinstance(base, ast.Attribute) else ""
        if bname in ("BaseException", "Exception") or bname.endswith(("Error", "Exception")):
            return True
    return False


def _docstring_ranges(tree: ast.AST) -> set[tuple[int, int]]:
    ranges: set[tuple[int, int]] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and _const_str(first.value) is not None:
                ranges.add((first.value.lineno, first.value.col_offset))
    return ranges


def _check_python_rename_semantics(before: Files, after: Files, renames: dict[str, str]) -> str:
    """Verify each old name in BEFORE leads to its one definition, is never an
    exception class or read via __name__/__qualname__, is not a string literal,
    and has no ambiguous attribute/keyword use."""
    old_set = set(renames)
    defs: dict[str, list[tuple[str, int, str, str]]] = {o: [] for o in old_set}  # (path, line, kind, owner_class)
    imported_mods: dict[str, set[str]] = {}
    trees_before: dict[str, ast.Module] = {}

    for path, entry in sorted(before.items()):
        if entry.mode not in PLAIN_MODES or not _is_python_entry(path, entry):
            continue
        text = _decode_text(entry.data)
        if text is None:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            return f"{path}:{e.lineno or 1}: syntax error before rename"
        trees_before[path] = tree
        mods: set[str] = set()
        for stmt in tree.body:
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    mods.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if stmt.name in old_set:
                    defs[stmt.name].append((path, stmt.lineno, "func", ""))
            elif isinstance(stmt, ast.ClassDef):
                if stmt.name in old_set:
                    if _is_exception_class(stmt):
                        return f"{path}:{stmt.lineno}: exception class '{stmt.name}' cannot be renamed privately: --pinned"
                    defs[stmt.name].append((path, stmt.lineno, "class", ""))
                for sub in stmt.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name in old_set:
                        defs[sub.name].append((path, sub.lineno, "method", stmt.name))
            elif isinstance(stmt, ast.Assign):
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name) and tgt.id in old_set:
                        defs[tgt.id].append((path, stmt.lineno, "var", ""))
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.target.id in old_set:
                defs[stmt.target.id].append((path, stmt.lineno, "var", ""))
        imported_mods[path] = mods

    # Also detect nested definitions of old names inside functions.
    for path, tree in trees_before.items():
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and sub.name in old_set:
                        defs[sub.name].append((path, sub.lineno, "nested", node.name))

    for old, found in defs.items():
        if len(found) > 1:
            p2, ln2, _, _ = found[1]
            return f"{p2}:{ln2}: second definition of '{old}': --pinned"

    # Walk each file's AST for forbidden uses of any old name.
    for path, tree in trees_before.items():
        docs = _docstring_ranges(tree)
        mods = imported_mods[path]

        def walk_node(node: ast.AST, cur_class: str) -> str:
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if (node.lineno, node.col_offset) not in docs and node.value in old_set:
                    return f"{path}:{node.lineno}: string literal equals '{node.value}': --pinned"
            elif isinstance(node, ast.keyword) and node.arg in old_set:
                return f"{path}:{node.lineno}: keyword argument '{node.arg}=': --pinned"
            elif isinstance(node, ast.Attribute):
                if node.attr in ("__name__", "__qualname__"):
                    if isinstance(node.value, ast.Name) and node.value.id in old_set:
                        return f"{path}:{node.lineno}: '{node.value.id}.{node.attr}' reads the name: --pinned"
                    if isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == "type":
                        if any(k == "class" for d in defs.values() for _, _, k, _ in d):
                            return f"{path}:{node.lineno}: 'type(...).{node.attr}' reads class name: --pinned"
                if node.attr in old_set:
                    dlist = defs[node.attr]
                    def_owner = dlist[0][3] if len(dlist) == 1 else ""
                    def_kind = dlist[0][2] if len(dlist) == 1 else ""
                    ok_self = (isinstance(node.value, ast.Name) and node.value.id == "self"
                               and def_kind == "method" and cur_class == def_owner)
                    ok_mod = (isinstance(node.value, ast.Name) and node.value.id in mods
                              and def_kind in ("func", "class", "var"))
                    if not (ok_self or ok_mod):
                        return f"{path}:{node.lineno}: attribute '.{node.attr}' on value cannot be proven: --pinned"
            next_cls = node.name if isinstance(node, ast.ClassDef) else cur_class
            for child in ast.iter_child_nodes(node):
                bad = walk_node(child, next_cls)
                if bad:
                    return bad
            return ""

        bad = walk_node(tree, "")
        if bad:
            return bad

    # Check strings in AFTER too (e.g. a string literal turned into new or left as old).
    new_set = set(renames.values())
    for path, entry in sorted(after.items()):
        if entry.mode not in PLAIN_MODES or not _is_python_entry(path, entry):
            continue
        text = _decode_text(entry.data)
        if text is None:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            return f"{path}:{e.lineno or 1}: syntax error after rename"
        docs = _docstring_ranges(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if (node.lineno, node.col_offset) not in docs and (node.value in old_set or node.value in new_set):
                    return f"{path}:{node.lineno}: string literal holds renamed identifier '{node.value}': --pinned"
    return ""


def _reverse_python_tokens(text: str, rev: dict[str, str], docs: set[tuple[int, int]]) -> str:
    """Turn back NAME tokens, whole-word COMMENT tokens and docstring STRING
    tokens in TEXT according to REV ({new: old}), leaving ordinary strings untouched."""
    word_re = re.compile(r"\b(" + "|".join(re.escape(k) for k in rev) + r")\b")
    out: list[str] = []
    pos_line, pos_col = 1, 0
    lines = text.splitlines(keepends=True)

    def advance(target_line: int, target_col: int) -> None:
        nonlocal pos_line, pos_col
        while pos_line < target_line:
            out.append(lines[pos_line - 1][pos_col:])
            pos_line += 1
            pos_col = 0
        if pos_col < target_col:
            out.append(lines[pos_line - 1][pos_col:target_col])
            pos_col = target_col

    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type in (tokenize.ENDMARKER, tokenize.ENCODING, tokenize.INDENT, tokenize.DEDENT):
            continue
        sline, scol = tok.start
        eline, ecol = tok.end
        advance(sline, scol)
        chunk = tok.string
        if tok.type == tokenize.NAME and chunk in rev:
            chunk = rev[chunk]
        elif tok.type == tokenize.COMMENT:
            chunk = word_re.sub(lambda m: rev[m.group(1)], chunk)
        elif tok.type == tokenize.STRING and (sline, scol) in docs:
            chunk = word_re.sub(lambda m: rev[m.group(1)], chunk)
        out.append(chunk)
        pos_line, pos_col = eline, ecol
    while pos_line <= len(lines):
        out.append(lines[pos_line - 1][pos_col:])
        pos_line += 1
        pos_col = 0
    return "".join(out)


def _first_diff_line(a: str, b: str) -> int:
    la, lb = a.splitlines(), b.splitlines()
    for i, (x, y) in enumerate(zip(la, lb), 1):
        if x != y:
            return i
    return min(len(la), len(lb)) + 1


def renamed_back(before: Files, after: Files, renames: dict[str, str], *,
                 doors: frozenset[str] = frozenset(), rules: PathRules = PathRules()) -> str:
    """Return '' when AFTER is proven to be BEFORE with RENAMES applied and
    nothing else; else a refusal naming file and line."""
    if not renames:
        return "no renames stated"
    rev: dict[str, str] = {}
    for old, new in renames.items():
        if not old.isidentifier() or not new.isidentifier() or old == new:
            return f"invalid rename '{old} -> {new}'"
        if old in doors:
            return f"'{old}' is a door and cannot be a private rename"
        if new in rev:
            return f"duplicate rename target '{new}'"
        rev[new] = old

    if set(before) != set(after):
        added = sorted(set(after) - set(before))
        deleted = sorted(set(before) - set(after))
        return f"files added/removed are no private rename: {added or deleted}"

    for path in sorted(before):
        eb, ea = before[path], after[path]
        if eb == ea:
            continue
        if eb.mode != ea.mode or eb.mode not in PLAIN_MODES:
            return f"{path}: mode or link changed ({eb.mode} -> {ea.mode}): not a private rename"

    sem_err = _check_python_rename_semantics(before, after, renames)
    if sem_err:
        return sem_err

    old_set, new_set = set(renames), set(rev)
    word_old = re.compile(r"\b(" + "|".join(re.escape(k) for k in old_set) + r")\b")
    word_new = re.compile(r"\b(" + "|".join(re.escape(k) for k in new_set) + r")\b")

    for path in sorted(before):
        eb, ea = before[path], after[path]
        if eb == ea:
            continue
        tb, ta = _decode_text(eb.data), _decode_text(ea.data)
        if tb is None or ta is None:
            return f"{path}: binary file changed: not a private rename"
        if _is_python_entry(path, eb):
            for tok in tokenize.generate_tokens(io.StringIO(tb).readline):
                if tok.type == tokenize.NAME and tok.string in new_set:
                    return f"{path}:{tok.start[0]}: new name '{tok.string}' already exists before rename"
            for tok in tokenize.generate_tokens(io.StringIO(ta).readline):
                if tok.type == tokenize.NAME and tok.string in old_set:
                    return f"{path}:{tok.start[0]}: old name '{tok.string}' still present after rename"
            docs = _docstring_ranges(ast.parse(ta))
            rebuilt = _reverse_python_tokens(ta, rev, docs)
            if rebuilt != tb:
                ln = _first_diff_line(tb, rebuilt)
                return f"{path}:{ln}: differs after reversing rename"
        elif kind_of(path, rules) == "docs":
            for lineno, line in enumerate(tb.splitlines(), 1):
                if word_new.search(line):
                    return f"{path}:{lineno}: new name already exists in text before rename"
            for lineno, line in enumerate(ta.splitlines(), 1):
                if word_old.search(line):
                    return f"{path}:{lineno}: old name still present in text after rename"
            rebuilt = word_new.sub(lambda m: rev[m.group(1)], ta)
            if rebuilt != tb:
                ln = _first_diff_line(tb, rebuilt)
                return f"{path}:{ln}: differs after reversing rename"
        else:
            return f"{path}: rename in non-Python file is not proven: --pinned"
    return ""


# ------------------------------------------------------------ needs_evidence

def needs_evidence(before: Files, after: Files, rules: PathRules,
                   tests: re.Pattern[str], bound: Bound) -> bool:
    """False only when every changed path stays within plain files (new as
    100644, existing mode kept) and is a filing (not bound, not a copy file),
    a non-door docs edit, or an unbound test edit touching no marker or stub."""
    all_paths = sorted(set(before) | set(after))
    changed = [p for p in all_paths if before.get(p) != after.get(p)]
    if not changed:
        return False

    for path in changed:
        eb, ea = before.get(path), after.get(path)
        if eb is not None and eb.mode not in PLAIN_MODES:
            return True
        if ea is not None and ea.mode not in PLAIN_MODES:
            return True
        if eb is None and ea is not None and ea.mode != "100644":
            return True
        if eb is not None and ea is not None and eb.mode != ea.mode:
            return True

        k = kind_of(path, rules)
        if k == "rule":
            return True
        if path in bound.files:
            return True
        if _is_filing(path, rules):
            if path in rules.copy_files:
                return True
            continue
        if k == "docs":
            if rules.door_docs_check is not None:
                tb = (_decode_text(eb.data) or "") if eb is not None else ""
                ta = (_decode_text(ea.data) or "") if ea is not None else ""
                if rules.door_docs_check(path, tb, ta):
                    return True
            continue

        # Must be an unbound test edit with no code, stub or @skeleton change.
        entry_ref = ea or eb
        if entry_ref is None:
            return True
        if not _is_python_entry(path, entry_ref):
            if k != "tests":
                return True
            continue

        tb = _decode_text(eb.data) if eb is not None else ""
        ta = _decode_text(ea.data) if ea is not None else ""
        if tb is None or ta is None:
            return True
        try:
            ub = {u.name: u for u in (_parse_py_units(tb, k, tests) if tb else [])}
            ua = {u.name: u for u in (_parse_py_units(ta, k, tests) if ta else [])}
        except SyntaxError:
            return True
        for name in sorted(set(ub) | set(ua)):
            u0, u1 = ub.get(name), ua.get(name)
            if u0 is not None and u1 is not None and u0.raw == u1.raw:
                continue
            kinds = {u.kind for u in (u0, u1) if u is not None}
            if kinds & {"code", "stub"}:
                return True
            marks0 = u0.marks if u0 is not None else ()
            marks1 = u1.marks if u1 is not None else ()
            if marks0 != marks1:
                return True
            short = name.rsplit(".", 1)[-1]
            if (name in bound.tests or short in bound.tests
                    or name in bound.units or short in bound.units):
                return True
    return False


# --------------------------------------------------------------------- hands

def _widened_unused_params(u0: PyUnit, u1: PyUnit) -> list[str]:
    """New parameters added to an existing non-stub function whose body is
    unchanged and never reads them (refusal 4)."""
    if u0.kind != "code" or u1.kind != "code":
        return []
    if not u0.params and not u1.params:
        return []
    added = [p for p in u1.params if p not in u0.params]
    if not added:
        return []
    if u0.body_raw != u1.body_raw:
        return []
    return [p for p in added if p not in u1.used_names]


def hands(before: Files, after: Files, me: Hand,
          tests: re.Pattern[str], rights: HandRights) -> list[str]:
    """Check BEFORE -> AFTER against the four refusals of Two hands.
    Returns [] when the change passes, else a list of refusal messages."""
    if before == after:
        return []

    rename_err = ""
    if rights.renames:
        rename_err = renamed_back(before, after, rights.renames, doors=rights.doors, rules=rights.rules)
        if not rename_err:
            return []

    rules = rights.rules
    refusals: list[str] = []
    if rename_err:
        refusals.append(f"rename refused: {rename_err}")

    code_changes: list[str] = []
    test_changes: list[str] = []
    enabled_replaces: set[str] = set()
    removed_tests: dict[str, tuple[str, PyUnit]] = {}
    changed_registrations: list[tuple[str, PyUnit, PyUnit]] = []
    removed_marked_tests: list[tuple[str, PyUnit]] = []

    all_paths = sorted(set(before) | set(after))
    for path in all_paths:
        eb, ea = before.get(path), after.get(path)
        if eb == ea:
            continue

        k = kind_of(path, rules)
        if k == "docs":
            continue
        if k == "rule":
            code_changes.append(path)
            continue

        # Mode / link / submodule changes on code/test files.
        if (eb is not None and eb.mode not in PLAIN_MODES) or (ea is not None and ea.mode not in PLAIN_MODES):
            code_changes.append(path)
            continue
        if eb is not None and ea is not None and eb.mode != ea.mode:
            code_changes.append(path)
            continue

        ref_entry = ea or eb
        assert ref_entry is not None
        if not _is_python_entry(path, ref_entry):
            if k == "tests":
                test_changes.append(path)
            else:
                mixed = unreadable_mixed_files({path: ref_entry}, rules, tests)
                if mixed:
                    refusals.extend(mixed)
                else:
                    code_changes.append(path)
            continue

        tb = _decode_text(eb.data) if eb is not None else ""
        ta = _decode_text(ea.data) if ea is not None else ""
        if tb is None or ta is None:
            code_changes.append(path)
            continue

        try:
            ub = {u.name: u for u in (_parse_py_units(tb, k, tests) if tb else [])}
            ua = {u.name: u for u in (_parse_py_units(ta, k, tests) if ta else [])}
        except SyntaxError as e:
            refusals.append(f"{path}:{e.lineno or 1}: syntax error ({e.msg})")
            continue

        for name in sorted(set(ub) | set(ua)):
            u0, u1 = ub.get(name), ua.get(name)
            if u0 is not None and u1 is not None and u0.raw == u1.raw:
                continue

            # Added unit
            if u0 is None and u1 is not None:
                if u1.kind == "meta":
                    continue
                if u1.kind == "stub":
                    if rights.role == "build":
                        refusals.append(f"{path}:{u1.lineno}: build role added stub '{name}'")
                    continue
                if u1.kind == "code":
                    code_changes.append(f"{path}:{name}")
                    continue
                # test / test_helper / registration added
                for m in u1.marks:
                    if m.by and m.by != me:
                        refusals.append(f"{path}:{m.lineno}: @skeleton on '{name}' names hand '{m.by}', not '{me}'")
                    if rights.role == "build":
                        refusals.append(f"{path}:{m.lineno}: build role may not add @skeleton on '{name}'")
                test_changes.append(f"{path}:{name}")
                continue

            # Removed unit
            if u0 is not None and u1 is None:
                if u0.kind == "meta":
                    continue
                if u0.kind == "stub":
                    # Only @tests removing a withdrawn test's exclusive stub (or builder replacing stub with code,
                    # which is u0+u1, not removal).
                    if rights.role == "build" or not rights.withdrawn:
                        code_changes.append(f"{path}:{name}")
                    continue
                if u0.kind == "code":
                    code_changes.append(f"{path}:{name}")
                    continue
                if u0.kind == "test":
                    if u0.marks:
                        removed_marked_tests.append((path, u0))
                    else:
                        removed_tests[name] = (path, u0)
                        removed_tests[name.rsplit(".", 1)[-1]] = (path, u0)
                    continue
                test_changes.append(f"{path}:{name}")
                continue

            # Modified unit (u0 and u1 both exist)
            assert u0 is not None and u1 is not None
            if u0.kind == "meta" and u1.kind == "meta":
                continue

            # Stub -> code (builder implementing a stub)
            if u0.kind == "stub" and u1.kind == "code":
                code_changes.append(f"{path}:{name}")
                continue

            # Code -> code: check refusal 4 (widened signature ignoring new parameter)
            if u0.kind == "code" and u1.kind == "code":
                unused = _widened_unused_params(u0, u1)
                if unused:
                    if not rights.build_follows:
                        refusals.append(
                            f"{path}:{u1.lineno}: stub for '{name}' adds unused parameter(s) "
                            f"{', '.join(unused)} that its body ignores -- publish with its build"
                        )
                    continue
                code_changes.append(f"{path}:{name}")
                continue

            if u0.kind == "stub" and u1.kind == "stub":
                continue

            if u0.kind == "registration" and u1.kind == "registration":
                changed_registrations.append((path, u0, u1))
                continue

            # Test unit modified: check @skeleton transitions
            if u0.kind == "test" or u1.kind == "test":
                if u0.marks and not u1.marks:
                    # @skeleton line removed, test kept
                    mark = u0.marks[0]
                    if mark.by == me:
                        refusals.append(
                            f"{path}:{mark.lineno}: cannot remove @skeleton on '{name}' -- "
                            f"written by your own hand '{me}'"
                        )
                    elif rights.role == "tests":
                        refusals.append(f"{path}:{mark.lineno}: tests role may not enable @skeleton test '{name}'")
                    elif u0.without_skeleton != u1.without_skeleton:
                        refusals.append(f"{path}:{u1.lineno}: test body of '{name}' changed while removing @skeleton")
                    else:
                        # Valid builder enable! Record any replaces= target.
                        if mark.replaces:
                            enabled_replaces.add(mark.replaces)
                    continue

                if not u0.marks and u1.marks:
                    for m in u1.marks:
                        if m.by and m.by != me:
                            refusals.append(
                                f"{path}:{m.lineno}: @skeleton on '{name}' names hand '{m.by}', not '{me}'"
                            )
                        if rights.role == "build":
                            refusals.append(f"{path}:{m.lineno}: build role may not add @skeleton on '{name}'")
                    test_changes.append(f"{path}:{name}")
                    continue

                if u0.marks != u1.marks:
                    refusals.append(f"{path}:{u1.lineno}: @skeleton marker on '{name}' changed without withdrawal")
                    continue

                # Body changed without marker change
                test_changes.append(f"{path}:{name}")
                continue

            # Test helper / fixture modified
            test_changes.append(f"{path}:{name}")

    # Evaluate removed marked tests (Table row 2: @tests after w untested).
    withdrawn_removed: set[str] = set()
    for path, u0 in removed_marked_tests:
        short = u0.name.rsplit(".", 1)[-1]
        if rights.role == "build" or (u0.name not in rights.withdrawn and short not in rights.withdrawn):
            refusals.append(
                f"{path}:{u0.lineno}: cannot remove @skeleton test '{u0.name}' without withdrawal (w untested)"
            )
        else:
            withdrawn_removed.add(u0.name)
            withdrawn_removed.add(short)

    # Evaluate removed unmarked tests (Table row 3: builder retiring exact replaces= target).
    retired_tests: set[str] = set()
    seen_removed: set[tuple[str, str]] = set()
    for _, (path, u0) in removed_tests.items():
        if (path, u0.name) in seen_removed:
            continue
        seen_removed.add((path, u0.name))
        short = u0.name.rsplit(".", 1)[-1]
        if u0.name in enabled_replaces or short in enabled_replaces:
            retired_tests.add(u0.name)
            retired_tests.add(short)
        else:
            test_changes.append(f"{path}:{u0.name}")

    # Evaluate registration changes (exempt only exact retirement or exact withdrawal removal).
    allowed_reg_removals = retired_tests | withdrawn_removed
    for path, u0, u1 in changed_registrations:
        if allowed_reg_removals and _registration_without(u0, allowed_reg_removals) == _registration_without(u1, set()):
            continue
        test_changes.append(f"{path}:{u1.name}")

    # Role checks and Refusal 1 (code + test/helper/fixture/registration changed together).
    if rights.role == "tests" and code_changes:
        refusals.append(f"tests role changed product code: {', '.join(code_changes)}")
    if code_changes and test_changes:
        refusals.append(
            f"code ({', '.join(code_changes)}) and test/helper/fixture/registration "
            f"({', '.join(test_changes)}) changed together -- a whole revert is proven at the gate"
        )
    return refusals


# ------------------------------------------------ line-level reverse patching

def _reverse_hunks(before_lines: list[str], after_lines: list[str],
                   current_lines: list[str], *,
                   skip_ranges: Sequence[tuple[int, int]] = ()) -> list[str] | tuple[int, ...]:
    """Reverse the edits BEFORE_LINES -> AFTER_LINES inside CURRENT_LINES,
    skipping edits whose AFTER lines lie strictly inside SKIP_RANGES (1-based
    inclusive). Returns the new lines, or a tuple of conflicting 1-based lines."""
    sm = difflib.SequenceMatcher(a=before_lines, b=after_lines, autojunk=False)
    ops = [op for op in sm.get_opcodes() if op[0] != "equal"]
    if not ops:
        return list(current_lines)

    def in_skip(j1: int, j2: int) -> bool:
        if not skip_ranges:
            return False
        start, end = j1 + 1, max(j1 + 1, j2)
        return any(s <= start and end <= e for s, e in skip_ranges)

    # Apply non-skipped ops from bottom to top so earlier line numbers stay stable.
    res = list(current_lines)
    for tag, i1, i2, j1, j2 in reversed(ops):
        if in_skip(j1, j2):
            continue
        old_chunk = before_lines[i1:i2]
        new_chunk = after_lines[j1:j2]

        if tag in ("replace", "insert"):
            # Find new_chunk in res near j1, verifying surrounding context when available.
            pos = _find_chunk(res, new_chunk, j1, after_lines, j1, j2)
            if pos is None:
                return tuple(range(j1 + 1, max(j1 + 2, j2 + 1)))
            res[pos:pos + len(new_chunk)] = old_chunk
        elif tag == "delete":
            pos = _find_insert_point(res, after_lines, j1)
            if pos is None:
                return (j1 + 1,)
            res[pos:pos] = old_chunk
    return res


def _find_chunk(res: list[str], chunk: list[str], hint: int,
                after_lines: list[str], j1: int, j2: int) -> int | None:
    if not chunk:
        return None
    ctx_before = after_lines[max(0, j1 - 1):j1]
    ctx_after = after_lines[j2:min(len(after_lines), j2 + 1)]
    candidates: list[int] = []
    n = len(chunk)
    for idx in range(0, len(res) - n + 1):
        if res[idx:idx + n] == chunk:
            candidates.append(idx)
    if not candidates:
        return None
    # Prefer a match whose immediate context matches too.
    best = [
        idx for idx in candidates
        if (not ctx_before or (idx > 0 and res[idx - 1:idx] == ctx_before))
        and (not ctx_after or (idx + n < len(res) and res[idx + n:idx + n + 1] == ctx_after))
    ]
    pool = best or candidates
    return min(pool, key=lambda idx: abs(idx - hint))


def _find_insert_point(res: list[str], after_lines: list[str], j1: int) -> int | None:
    ctx_before = after_lines[max(0, j1 - 1):j1]
    ctx_after = after_lines[j1:min(len(after_lines), j1 + 1)]
    candidates: list[int] = []
    for idx in range(0, len(res) + 1):
        ok_b = not ctx_before or (idx > 0 and res[idx - 1:idx] == ctx_before)
        ok_a = not ctx_after or (idx < len(res) and res[idx:idx + 1] == ctx_after)
        if ok_b and ok_a:
            candidates.append(idx)
    if not candidates:
        return None
    return min(candidates, key=lambda idx: abs(idx - j1))


def _test_line_ranges(source: str, file_kind: WorkKind, tests: re.Pattern[str]) -> list[tuple[int, int]]:
    try:
        units = _parse_py_units(source, file_kind, tests)
    except SyntaxError:
        return []
    return [(u.lineno, u.end_lineno) for u in units if u.kind in ("test", "test_helper", "registration")]


def _later_patch_touching(steps: list[Files], start_idx: int, out: set[int],
                          path: str, lines: tuple[int, ...]) -> int:
    """Find the earliest later patch (> start_idx, not in out) that changed PATH."""
    for k in range(start_idx + 1, len(steps) - 1):
        if k in out:
            continue
        if steps[k].get(path) != steps[k + 1].get(path):
            return k
    return start_idx + 1 if start_idx + 1 < len(steps) - 1 else start_idx


# --------------------------------------------------------------- without_fix

def without_fix(steps: list[Files], out: set[int], tests: re.Pattern[str],
                rules: PathRules = PathRules()) -> Files | Inseparable:
    """Take patches OUT (0-based indices into STEPS[i] -> STEPS[i+1]) out of the
    final tree STEPS[-1], reversing product changes in descending order while
    keeping every other edit and the final enabled tests, helpers and fixtures."""
    if len(steps) < 2:
        return dict(steps[-1]) if steps else {}
    current: Files = dict(steps[-1])

    for idx in sorted(out, reverse=True):
        if idx < 0 or idx >= len(steps) - 1:
            raise ValueError(f"patch index {idx} out of range 0..{len(steps) - 2}")
        sb, sa = steps[idx], steps[idx + 1]
        for path in sorted(set(sb) | set(sa)):
            eb, ea = sb.get(path), sa.get(path)
            if eb == ea:
                continue
            k = kind_of(path, rules)
            if k in ("tests", "docs"):
                continue

            cur = current.get(path)
            if eb is None and ea is not None:
                # Product file added by patch idx: remove if still equal, else inseparable.
                if cur == ea:
                    current.pop(path, None)
                else:
                    later = _later_patch_touching(steps, idx, out, path, (1,))
                    return Inseparable(later, path, (1,), f"later patch {later} modified added file {path}")
                continue
            if eb is not None and ea is None:
                # Product file deleted by patch idx: restore if still absent.
                if cur is None:
                    current[path] = eb
                else:
                    later = _later_patch_touching(steps, idx, out, path, (1,))
                    return Inseparable(later, path, (1,), f"later patch {later} recreated {path}")
                continue

            assert eb is not None and ea is not None
            if cur is None:
                later = _later_patch_touching(steps, idx, out, path, (1,))
                return Inseparable(later, path, (1,), f"later patch {later} deleted {path}")

            tb, ta, tc = _decode_text(eb.data), _decode_text(ea.data), _decode_text(cur.data)
            if tb is None or ta is None or tc is None:
                if cur == ea:
                    current[path] = eb
                else:
                    later = _later_patch_touching(steps, idx, out, path, (1,))
                    return Inseparable(later, path, (1,), f"binary file {path} modified by later patch {later}")
                continue

            skip = _test_line_ranges(ta, k, tests) if _is_python_entry(path, ea) else []
            rebuilt = _reverse_hunks(tb.splitlines(keepends=True), ta.splitlines(keepends=True),
                                     tc.splitlines(keepends=True), skip_ranges=skip)
            if isinstance(rebuilt, tuple):
                later = _later_patch_touching(steps, idx, out, path, rebuilt)
                return Inseparable(
                    later, path, rebuilt,
                    f"patch {idx} overlaps later patch {later} at {path}:{','.join(map(str, rebuilt))}",
                )
            current[path] = Entry(eb.mode, "".join(rebuilt).encode("utf-8"))
    return current


# --------------------------------------------------------------- reverted_by

def reverted_by(before: Files, after: Files, frozen: list[Files]) -> Files:
    """Prove AFTER reverses the exact net change of FROZEN (trees in landing
    order, modes included, keeping later unrelated edits), and return AFTER with
    the proven reversed entries set aside so the caller can hand the rest to
    hands()."""
    if len(frozen) < 2:
        raise RevertError("frozen must hold at least two trees (before and after)")

    expected: Files = dict(before)
    touched: set[str] = set()
    for idx in range(len(frozen) - 2, -1, -1):
        fb, fa = frozen[idx], frozen[idx + 1]
        for path in sorted(set(fb) | set(fa)):
            eb, ea = fb.get(path), fa.get(path)
            if eb == ea:
                continue
            touched.add(path)
            cur = expected.get(path)
            if eb is None and ea is not None:
                if cur is None:
                    raise RevertError(f"{path}: already absent before revert")
                if cur == ea:
                    expected.pop(path, None)
                    continue
                ta, tc = _decode_text(ea.data), _decode_text(cur.data)
                if ta is None or tc is None:
                    raise RevertError(f"{path}:1: cannot reverse added binary file")
                rev = _reverse_hunks([], ta.splitlines(keepends=True), tc.splitlines(keepends=True))
                if isinstance(rev, tuple):
                    raise RevertError(f"{path}:{rev[0]}: cannot reverse added lines")
                if not rev:
                    expected.pop(path, None)
                else:
                    expected[path] = Entry(cur.mode, "".join(rev).encode("utf-8"))
                continue
            if eb is not None and ea is None:
                if cur is not None:
                    raise RevertError(f"{path}:1: file exists where revert would restore deletion")
                expected[path] = eb
                continue
            assert eb is not None and ea is not None
            if cur is None:
                raise RevertError(f"{path}:1: file missing before revert")
            if cur.mode != ea.mode:
                raise RevertError(f"{path}: mode {cur.mode} does not match frozen {ea.mode}")
            if eb.mode not in PLAIN_MODES or ea.mode not in PLAIN_MODES:
                if cur != ea:
                    raise RevertError(f"{path}: entry changed since frozen")
                expected[path] = eb
                continue
            tb, ta, tc = _decode_text(eb.data), _decode_text(ea.data), _decode_text(cur.data)
            if tb is None or ta is None or tc is None:
                if cur.data != ea.data:
                    raise RevertError(f"{path}:1: binary bytes changed since frozen")
                expected[path] = eb
                continue
            rev = _reverse_hunks(tb.splitlines(keepends=True), ta.splitlines(keepends=True),
                                 tc.splitlines(keepends=True))
            if isinstance(rev, tuple):
                raise RevertError(f"{path}:{rev[0]}: cannot reverse frozen change")
            expected[path] = Entry(eb.mode, "".join(rev).encode("utf-8"))

    # Every touched path in AFTER must match EXPECTED byte for byte (and mode).
    rest: Files = dict(after)
    for path in sorted(touched):
        exp = expected.get(path)
        got = after.get(path)
        if exp != got:
            if exp is None or got is None:
                raise RevertError(f"{path}:1: revert did not match expected presence/deletion")
            if exp.mode != got.mode:
                raise RevertError(f"{path}: mode {got.mode}, expected {exp.mode}")
            te, tg = _decode_text(exp.data), _decode_text(got.data)
            ln = _first_diff_line(te, tg) if te is not None and tg is not None else 1
            raise RevertError(f"{path}:{ln}: differs from exact reverse of frozen change")
        # Set this proven reversed entry aside (restore BEFORE's state into REST).
        if path in before:
            rest[path] = before[path]
        else:
            rest.pop(path, None)
    return rest


# ------------------------------------------------------------------------ CLI

def _git(cwd: Path, *args: str) -> bytes:
    got = subprocess.run(["git", *args], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if got.returncode != 0:
        msg = got.stderr.decode("utf-8", errors="replace").strip()
        raise err("00001", f"git {' '.join(args)}: {msg}")
    return got.stdout


def _git_files_at(repo: Path, rev: str, paths: Sequence[str]) -> Files:
    out: Files = {}
    for p in paths:
        norm = _norm_path(p)
        ls = subprocess.run(["git", "ls-tree", "-z", rev, "--", norm], cwd=repo,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if ls.returncode != 0 or not ls.stdout:
            continue
        meta, _, _ = ls.stdout.partition(b"\t")
        parts = meta.decode("utf-8").split()
        if len(parts) < 3:
            continue
        mode, obj_type, sha = parts[0], parts[1], parts[2]
        if mode == "160000" or obj_type == "commit":
            out[norm] = Entry("160000", sha.encode("ascii"))
        else:
            data = _git(repo, "cat-file", "blob", sha)
            out[norm] = Entry(mode, data)
    return out


def _worktree_files(repo: Path, paths: Sequence[str]) -> Files:
    out: Files = {}
    for p in paths:
        norm = _norm_path(p)
        full = repo / norm
        if not full.exists() and not full.is_symlink():
            continue
        if full.is_symlink():
            out[norm] = Entry("120000", os.readlink(full).encode("utf-8"))
        elif full.is_file():
            mode = "100755" if os.access(full, os.X_OK) else "100644"
            out[norm] = Entry(mode, full.read_bytes())
    return out


def _parse_renames(raw: Sequence[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in raw:
        if "=" not in item:
            raise err("00002", f"--rename takes <old>=<new>, got {item!r}")
        old, new = item.split("=", 1)
        out[old.strip()] = new.strip()
    return out


def build_id() -> str:
    """The first 12 hex digits of this file's own hash: which bytes run."""
    return hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()[:12]


def main(argv: Sequence[str]) -> int:
    p = argparse.ArgumentParser(
        prog="check-hands",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        usage="check-hands [-h] [--version] --base <commit> --me <hand> "
              "[--role <tests|build>] [--withdrawn <title>]... "
              "[--rename <old>=<new>]... [--test-names <re>] [<file>...]",
    )
    p.add_argument("--base", required=True, metavar="<commit>", help="base commit to compare against")
    p.add_argument("--me", required=True, metavar="<hand>", help="hand key of the current session")
    p.add_argument("--role", default="", choices=("", "tests", "build"), help="role of this change")
    p.add_argument("--withdrawn", action="append", default=[], metavar="<title>",
                   help="test name or title withdrawn by w untested")
    p.add_argument("--rename", action="append", default=[], metavar="<old>=<new>",
                   help="stated private identifier rename")
    p.add_argument("--test-names", default=DEFAULT_TEST_NAMES.pattern, metavar="<re>",
                   help="regex for test function/class names in code files")
    p.add_argument("--version", action="version", version=f"check-hands {VERSION} (build {build_id()})")
    p.add_argument("files", nargs="*", metavar="<file>", help="files to check (default: changed against --base)")
    a = p.parse_args(argv)

    repo = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel").decode("utf-8").strip())
    try:
        tests_re = re.compile(cast(str, a.test_names))
    except re.error as e:
        raise err("00003", f"--test-names: invalid regex: {e}") from e
    renames = _parse_renames(cast("list[str]", a.rename))

    raw_files = cast("list[str]", a.files)
    if not raw_files:
        diff_out = _git(repo, "diff", "--name-only", cast(str, a.base)).decode("utf-8")
        raw_files = [ln.strip() for ln in diff_out.splitlines() if ln.strip()]

    before = _git_files_at(repo, cast(str, a.base), raw_files)
    after = _worktree_files(repo, raw_files)
    rights = HandRights(
        role=cast(Role, a.role),
        withdrawn=frozenset(cast("list[str]", a.withdrawn)),
        renames=renames,
    )
    refusals = hands(before, after, cast(str, a.me), tests_re, rights)
    if refusals:
        for line in refusals:
            print(f"check-hands: REFUSED: {line}")
        return EXIT_REFUSED
    note = "private rename proven by bytes" if renames else "hands not verified"
    print(f"check-hands: ok ({note})")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print("check-hands: interrupted", file=sys.stderr)
        sys.exit(EXIT_INTERRUPT)
    except Err as e:
        print(f"ERROR {e.code} [{e.exit_code}]: {e.text}", file=sys.stderr)
        sys.exit(e.exit_code)
    except Exception as e:
        fd, trace = tempfile.mkstemp(prefix="check-hands-trace.", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            traceback.print_exc(file=fh)
        print(f"ERROR 00004 [{EXIT_SOFTWARE}]: {type(e).__name__}: {e} (trace: {trace})", file=sys.stderr)
        sys.exit(EXIT_SOFTWARE)
