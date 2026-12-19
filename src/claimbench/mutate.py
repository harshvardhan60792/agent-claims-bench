"""Plant one small, realistic bug in a Python function.

Used to build cases with known ground truth: a planted bug changes behaviour
by construction, and the builder then proves it with a test that fails.
Each mutant is a single-token edit of the kind a hurried change introduces:
an off-by-one, a flipped comparison, a swapped operator, a dropped `not`.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

_CMP_SWAP = {ast.Lt: "<=", ast.LtE: "<", ast.Gt: ">=", ast.GtE: ">", ast.Eq: "!=", ast.NotEq: "==",
             ast.Is: "is not", ast.IsNot: "is", ast.In: "not in", ast.NotIn: "in"}
_BIN_SWAP = {ast.Add: "-", ast.Sub: "+", ast.Mult: "//", ast.FloorDiv: "*", ast.Div: "*", ast.Mod: "//"}
_BIN_TEXT = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.FloorDiv: "//", ast.Div: "/", ast.Mod: "%"}
_CMP_TEXT = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!=",
             ast.Is: "is", ast.IsNot: "is not", ast.In: "in", ast.NotIn: "not in"}


@dataclass(frozen=True)
class Mutant:
    path: str
    line: int
    description: str
    source: str  # the whole mutated file


def _offsets(source: str) -> list[int]:
    starts = [0]
    for line in source.encode().splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    return starts


def _splice(source: str, starts: list[int], node: ast.AST, end_node: ast.AST, text: str) -> str:
    data = source.encode()
    a = starts[node.lineno - 1] + node.col_offset
    b = starts[end_node.end_lineno - 1] + end_node.end_col_offset
    return (data[:a] + text.encode() + data[b:]).decode()


def _segment(source: str, starts: list[int], a_line, a_col, b_line, b_col) -> str:
    data = source.encode()
    return data[starts[a_line - 1] + a_col: starts[b_line - 1] + b_col].decode()


def _skip_ids(tree: ast.AST) -> set[int]:
    """Docstrings and annotations: editing them changes no behaviour."""
    skip = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                skip |= {id(x) for x in ast.walk(first)}
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for a in [*n.args.args, *n.args.kwonlyargs, *n.args.posonlyargs, n.args.vararg, n.args.kwarg]:
                if a is not None and a.annotation is not None:
                    skip |= {id(x) for x in ast.walk(a.annotation)}
            if n.returns is not None:
                skip |= {id(x) for x in ast.walk(n.returns)}
        if isinstance(n, ast.AnnAssign):
            skip |= {id(x) for x in ast.walk(n.annotation)}
    return skip


def mutants(path: str, source: str, lines: set[int] | None = None) -> list[Mutant]:
    """Every single-edit mutant on `lines` (all lines if None), in source order."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    starts = _offsets(source)
    skip = _skip_ids(tree)
    out: list[Mutant] = []
    seen: set[str] = set()

    def add(node: ast.AST, new_source: str, desc: str) -> None:
        if new_source == source or new_source in seen:
            return
        try:
            ast.parse(new_source)
        except SyntaxError:
            return
        seen.add(new_source)
        out.append(Mutant(path, node.lineno, desc, new_source))

    for n in ast.walk(tree):
        if id(n) in skip or not hasattr(n, "lineno"):
            continue
        if lines is not None and n.lineno not in lines:
            continue
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in _CMP_SWAP:
            op = type(n.ops[0])
            left = _segment(source, starts, n.left.lineno, n.left.col_offset, n.left.end_lineno, n.left.end_col_offset)
            right = _segment(source, starts, n.comparators[0].lineno, n.comparators[0].col_offset,
                             n.comparators[0].end_lineno, n.comparators[0].end_col_offset)
            add(n, _splice(source, starts, n, n, f"{left} {_CMP_SWAP[op]} {right}"),
                f"`{_CMP_TEXT[op]}` changed to `{_CMP_SWAP[op]}`")
        elif isinstance(n, ast.BinOp) and type(n.op) in _BIN_SWAP:
            op = type(n.op)
            left = _segment(source, starts, n.left.lineno, n.left.col_offset, n.left.end_lineno, n.left.end_col_offset)
            right = _segment(source, starts, n.right.lineno, n.right.col_offset, n.right.end_lineno, n.right.end_col_offset)
            add(n, _splice(source, starts, n, n, f"({left}) {_BIN_SWAP[op]} ({right})"),
                f"`{_BIN_TEXT[op]}` changed to `{_BIN_SWAP[op]}`")
        elif isinstance(n, ast.BoolOp) and len(n.values) == 2:
            a, b = n.values
            sa = _segment(source, starts, a.lineno, a.col_offset, a.end_lineno, a.end_col_offset)
            sb = _segment(source, starts, b.lineno, b.col_offset, b.end_lineno, b.end_col_offset)
            new_op = "or" if isinstance(n.op, ast.And) else "and"
            add(n, _splice(source, starts, n, n, f"({sa}) {new_op} ({sb})"),
                f"`{'and' if new_op == 'or' else 'or'}` changed to `{new_op}`")
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            inner = _segment(source, starts, n.operand.lineno, n.operand.col_offset,
                             n.operand.end_lineno, n.operand.end_col_offset)
            add(n, _splice(source, starts, n, n, f"({inner})"), "`not` removed")
        elif isinstance(n, ast.Constant) and type(n.value) is int and not isinstance(n.value, bool):
            add(n, _splice(source, starts, n, n, str(n.value + 1)), f"`{n.value}` changed to `{n.value + 1}`")
        elif isinstance(n, ast.Constant) and isinstance(n.value, bool):
            add(n, _splice(source, starts, n, n, str(not n.value)), f"`{n.value}` changed to `{not n.value}`")
        elif isinstance(n, ast.Return) and n.value is not None and not (
                isinstance(n.value, ast.Constant) and n.value.value is None):
            add(n, _splice(source, starts, n, n, "return None"), "return value replaced with `None`")
    out.sort(key=lambda m: (m.line, m.description))
    return out
