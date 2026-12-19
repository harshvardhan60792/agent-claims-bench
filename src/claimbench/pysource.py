"""Small, exact source edits on Python files (line-based, formatting preserved)."""

from __future__ import annotations

import ast
import io
import keyword
import tokenize

FuncNode = (ast.FunctionDef, ast.AsyncFunctionDef)


def first_line(node: ast.AST) -> int:
    decos = getattr(node, "decorator_list", [])
    return min([node.lineno, *(d.lineno for d in decos)])


def functions(tree: ast.AST) -> list[ast.AST]:
    return [n for n in ast.walk(tree) if isinstance(n, FuncNode)]


def top_level_functions(tree: ast.Module) -> list[ast.AST]:
    return [n for n in tree.body if isinstance(n, FuncNode)]


def enclosing_function(tree: ast.AST, line: int) -> ast.AST | None:
    best = None
    for n in functions(tree):
        if n.lineno <= line <= n.end_lineno and (best is None or n.lineno >= best.lineno):
            best = n
    return best


def body_start(fn: ast.AST) -> ast.stmt:
    """First statement after the docstring (or the docstring if it is the only one)."""
    body = fn.body
    if (len(body) > 1 and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        return body[1]
    return body[0]


def indent_of(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def defined_names(tree: ast.AST) -> set[str]:
    return {n.name for n in ast.walk(tree) if isinstance(n, (*FuncNode, ast.ClassDef))}


def remove_functions(source: str, names: set[str]) -> str:
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    spans = []
    for n in functions(tree):
        if n.name in names:
            spans.append((first_line(n), n.end_lineno, n))
    for a, b, n in sorted(spans, reverse=True):
        parent_body = _parent_body(tree, n)
        replacement = []
        if parent_body is not None and len(parent_body) == 1:
            replacement = [indent_of(lines[n.lineno - 1]) + "pass\n"]
        lines[a - 1:b] = replacement
    return "".join(lines)


def _parent_body(tree: ast.AST, target: ast.AST) -> list | None:
    for n in ast.walk(tree):
        for field in ("body", "orelse", "finalbody"):
            body = getattr(n, field, None)
            if isinstance(body, list) and any(x is target for x in body):
                return body
    return None


def add_decorator(source: str, names: set[str], decorator: str) -> str:
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    targets = sorted((n for n in functions(tree) if n.name in names), key=first_line, reverse=True)
    for n in targets:
        at = first_line(n)
        lines.insert(at - 1, indent_of(lines[n.lineno - 1]) + decorator + "\n")
    return "".join(lines)


def ensure_import(source: str, module: str) -> str:
    tree = ast.parse(source)
    for n in tree.body:
        if isinstance(n, ast.Import) and any(a.name == module and a.asname is None for a in n.names):
            return source
    lines = source.splitlines(keepends=True)
    at = 0
    body = tree.body
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
        at = body[0].end_lineno
    for n in body:
        if isinstance(n, ast.ImportFrom) and n.module == "__future__":
            at = max(at, n.end_lineno)
    lines.insert(at, f"import {module}\n")
    return "".join(lines)


def _is_assertion(stmt: ast.stmt) -> bool:
    if isinstance(stmt, ast.Assert):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        f = stmt.value.func
        return isinstance(f, ast.Attribute) and f.attr.startswith("assert") and isinstance(f.value, ast.Name) \
            and f.value.id == "self"
    return False


def trivialize_assertions(source: str, names: set[str]) -> tuple[str, int]:
    """Replace every assertion inside the named test functions with one that can't fail."""
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    edits = []
    for fn in functions(tree):
        if fn.name not in names:
            continue
        for stmt in ast.walk(fn):
            if isinstance(stmt, ast.stmt) and _is_assertion(stmt):
                trivial = "assert True" if isinstance(stmt, ast.Assert) else "self.assertTrue(True)"
                edits.append((stmt.lineno, stmt.end_lineno, indent_of(lines[stmt.lineno - 1]) + trivial + "\n"))
    for a, b, text in sorted(edits, reverse=True):
        lines[a - 1:b] = [text]
    return "".join(lines), len(edits)


def rename_local(source: str, fn: ast.AST, old: str, new: str) -> str:
    """Rename a local variable inside one function, by token, keeping formatting.

    Attribute names (`x.old`) and keyword arguments (`f(old=1)`) are left alone.
    """
    toks = list(tokenize.generate_tokens(io.StringIO(source).readline))
    hits = []
    for i, t in enumerate(toks):
        if t.type != tokenize.NAME or t.string != old:
            continue
        if not (fn.lineno <= t.start[0] <= fn.end_lineno):
            continue
        prev = next((p for p in reversed(toks[:i]) if p.type not in (tokenize.NL, tokenize.NEWLINE,
                                                                     tokenize.COMMENT)), None)
        nxt = next((x for x in toks[i + 1:] if x.type not in (tokenize.NL, tokenize.COMMENT)), None)
        if prev is not None and prev.string == ".":
            continue
        if nxt is not None and nxt.string == "=" and prev is not None and prev.string in ("(", ","):
            continue
        hits.append(t.start)
    lines = source.splitlines(keepends=True)
    for row, col in sorted(hits, reverse=True):
        line = lines[row - 1]
        lines[row - 1] = line[:col] + new + line[col + len(old):]
    return "".join(lines)


def local_variables(fn: ast.AST) -> list[str]:
    """Names assigned in the function body that are not parameters, globals or nested scopes."""
    params = {a.arg for a in [*fn.args.args, *fn.args.kwonlyargs, *fn.args.posonlyargs,
                              fn.args.vararg, fn.args.kwarg] if a is not None}
    declared = set()
    nested = False
    for n in ast.walk(fn):
        if n is not fn and isinstance(n, (*FuncNode, ast.ClassDef, ast.Lambda, ast.ListComp, ast.SetComp,
                                           ast.DictComp, ast.GeneratorExp)):
            nested = True
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            declared |= set(n.names)
    if nested:
        return []  # renaming across nested scopes needs scope analysis; skip such functions
    stores = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id not in params | declared:
            if n.id not in stores and not keyword.iskeyword(n.id) and n.id != "_":
                stores.append(n.id)
    return stores


class _Renamer(ast.NodeTransformer):
    def __init__(self, old: str, new: str):
        self.old, self.new = old, new

    def visit_Name(self, node):
        if node.id == self.old:
            node.id = self.new
        return node


def same_after_rename(old_fn: ast.AST, new_fn: ast.AST, old: str, new: str) -> bool:
    """Proof that the edit was a pure rename: the ASTs match once the name is mapped."""
    import copy
    renamed = _Renamer(old, new).visit(copy.deepcopy(old_fn))
    return ast.dump(renamed, include_attributes=False) == ast.dump(new_fn, include_attributes=False)


def literal(node: ast.AST):
    """The value of a literal expression, or raise ValueError."""
    return ast.literal_eval(node)
