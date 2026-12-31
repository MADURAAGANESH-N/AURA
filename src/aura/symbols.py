"""Source-located lexical definitions extracted without executing code."""

import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class Symbol:
    name: str
    qualified_name: str
    kind: str
    line: int
    end_line: int
    column: int
    parameters: list[str]


def extract_symbols(tree: ast.AST) -> list[Symbol]:
    symbols: list[Symbol] = []
    pending = [(tree, "")]
    while pending:
        node, scope = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            qualified = f"{scope}.{node.name}" if scope else node.name
            parameters = []
            kind = "class"
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function"
                args = node.args
                parameters = [a.arg for a in (*args.posonlyargs, *args.args)]
                if args.vararg:
                    parameters.append("*" + args.vararg.arg)
                parameters.extend(a.arg for a in args.kwonlyargs)
                if args.kwarg:
                    parameters.append("**" + args.kwarg.arg)
            symbols.append(
                Symbol(
                    node.name,
                    qualified,
                    kind,
                    node.lineno,
                    node.end_lineno or node.lineno,
                    node.col_offset,
                    parameters,
                )
            )
            scope = qualified
        pending.extend((child, scope) for child in reversed(list(ast.iter_child_nodes(node))))
    return sorted(symbols, key=lambda symbol: (symbol.line, symbol.column))
