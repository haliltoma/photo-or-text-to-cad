"""No import cycles inside the package, and every module imports on its own.

The import graph is read from the source (``ast``), module level only: an import inside a
function is a deliberate lazy edge (heavy libraries, the daemon's cheap start-up). ``from pkg
import name`` counts as an import of the package ITSELF (its ``__init__``), because that is what
runs: a module that does so and is imported by that ``__init__`` is a cycle waiting for the
wrong import order. Import a submodule as ``import pkg.sub as sub`` (or from it directly).
"""

from __future__ import annotations

import ast
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
PKG = "cadai_core"
SKIP_PARTS = {"graphify-out", "__pycache__"}


def modules() -> dict[str, Path]:
    found: dict[str, Path] = {}
    for f in sorted((SRC / PKG).rglob("*.py")):
        if SKIP_PARTS & set(f.parts):
            continue
        parts = f.relative_to(SRC).with_suffix("").parts
        found[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = f
    return found


def _top_level(body: list[ast.stmt]):
    for node in body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            yield node
        elif isinstance(node, ast.If):
            test = ast.unparse(node.test)
            if "TYPE_CHECKING" not in test:  # type-only imports never run
                yield from _top_level(node.body + node.orelse)
        elif isinstance(node, ast.Try):
            handlers = [s for h in node.handlers for s in h.body]
            yield from _top_level(node.body + node.orelse + node.finalbody + handlers)


def _targets(name: str, is_pkg: bool, node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    if node.level:
        base = name.split(".") if is_pkg else name.split(".")[:-1]
        base = base[: len(base) - (node.level - 1)]
        return [".".join([*base, *([node.module] if node.module else [])])]
    return [node.module or ""]


def import_graph() -> dict[str, set[str]]:
    mods = modules()
    graph: dict[str, set[str]] = {}
    for name, path in mods.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        deps: set[str] = set()
        for node in _top_level(tree.body):
            for target in _targets(name, path.name == "__init__.py", node):
                while target not in mods and "." in target:  # "a.b.c.name" -> the module a.b.c
                    target = target.rsplit(".", 1)[0]
                if target in mods and target != name:
                    deps.add(target)
        graph[name] = deps
    return graph


def cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Strongly connected components of more than one module (Tarjan)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    found: list[list[str]] = []

    def visit(v: str) -> None:
        index[v] = low[v] = len(index)
        stack.append(v)
        on.add(v)
        for w in sorted(graph[v]):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                found.append(sorted(comp))

    for v in sorted(graph):
        if v not in index:
            visit(v)
    return found


def test_the_import_graph_has_no_cycle_inside_the_package() -> None:
    assert cycles(import_graph()) == []


def test_the_cycle_finder_finds_the_three_cycles_the_review_named() -> None:
    """Pins the detector: the old shapes (a submodule importing its own package's ``__init__``
    which imports it back) are cycles."""
    graph = {
        "p": {"p.a"},
        "p.a": {"p.b"},
        "p.b": {"p"},  # from . import x  ->  the package __init__
        "q": set(),
    }
    assert cycles(graph) == [["p", "p.a", "p.b"]]
    assert cycles({"a": {"b"}, "b": set()}) == []


def test_the_graph_sees_a_package_name_import_as_an_import_of_the_package() -> None:
    graph = import_graph()
    assert "cadai_core.stations.feedback" in graph and "cadai_core.stations.printability" in graph
    # direct module imports instead of the package's __init__
    assert "cadai_core.stations" not in graph["cadai_core.stations.printability"]
    assert "cadai_core.slicer" not in graph["cadai_core.slicer.orca"]
    assert "cadai_core.daemon" not in graph["cadai_core.daemon.app"]


def _import_alone(name: str) -> tuple[str, int, str]:
    proc = subprocess.run(
        [sys.executable, "-I", "-c", f"import {name}"],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    return name, proc.returncode, proc.stderr.strip().splitlines()[-1] if proc.stderr else ""


def test_every_module_imports_in_a_fresh_interpreter_on_its_own() -> None:
    names = sorted(modules())
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_import_alone, names))
    failed = [(n, why) for n, code, why in results if code != 0]
    assert not failed, failed


@pytest.mark.parametrize("name", ["cadai_core.stations.feedback", "cadai_core.slicer.orca"])
def test_the_modules_of_the_old_cycles_import_first_in_a_fresh_interpreter(name: str) -> None:
    assert _import_alone(name)[1] == 0
