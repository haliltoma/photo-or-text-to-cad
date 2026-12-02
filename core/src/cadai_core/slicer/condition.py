"""Evaluator for the ``compatible_printers_condition`` / ``compatible_prints_condition`` language.

Stock profiles use a small slice of the Slic3r placeholder-parser expression language, e.g.
``printer_notes=~/.*PRINTER_MODEL_MK4.*/ and nozzle_diameter[0]==0.4``.

Implemented: ``or``/``||``, ``and``/``&&``, ``not``/``!``, parentheses, ``== != < > <= >=``,
``=~`` / ``!~`` (regex literal, full match as in the slicer), numbers, quoted strings,
``true``/``false``, variables with an optional ``[n]`` index.

Not implemented: arithmetic, ``?:``, function calls, ``in``. An expression that uses any of it,
or that reads a variable the config does not define, evaluates to ``None`` (unknown), never to
a guess. Three-valued (Kleene) logic keeps ``False and unknown`` = ``False``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

Tri = bool | None


class UnsupportedCondition(ValueError):
    """The expression uses syntax this evaluator does not implement."""


_TOKEN = re.compile(
    r"""\s*(?:
    (?P<num>-?\d+(?:\.\d+)?)
  | (?P<str>"[^"]*"|'[^']*')
  | (?P<op>==|!=|<=|>=|=~|!~|&&|\|\||<|>|!|\(|\)|\[|\])
  | (?P<id>[A-Za-z_][A-Za-z0-9_]*)
    )""",
    re.VERBOSE,
)


class _Parser:
    def __init__(self, text: str, config: Mapping[str, Any]):
        self.s = text
        self.i = 0
        self.cfg = config

    # -- lexing ---------------------------------------------------------------------------
    def _peek(self) -> tuple[str, str] | None:
        m = _TOKEN.match(self.s, self.i)
        if not m:
            if self.s[self.i :].strip():
                raise UnsupportedCondition(f"cannot tokenize at {self.s[self.i :][:20]!r}")
            return None
        kind = m.lastgroup or ""
        return kind, m.group(kind)

    def _take(self) -> tuple[str, str]:
        m = _TOKEN.match(self.s, self.i)
        if not m:
            raise UnsupportedCondition("unexpected end of expression")
        self.i = m.end()
        kind = m.lastgroup or ""
        return kind, m.group(kind)

    def _accept(self, *vals: str) -> str | None:
        t = self._peek()
        if t and t[1] in vals and t[0] in ("op", "id"):
            self._take()
            return t[1]
        return None

    def _regex(self) -> str:
        m = re.compile(r"\s*/((?:\\.|[^/\\])*)/").match(self.s, self.i)
        if not m:
            raise UnsupportedCondition("regex literal expected after =~ / !~")
        self.i = m.end()
        return m.group(1)

    # -- grammar --------------------------------------------------------------------------
    def parse(self) -> Tri:
        v = self._or()
        if self._peek() is not None:
            raise UnsupportedCondition(f"trailing input at {self.s[self.i :][:20]!r}")
        return _as_tri(v)

    def _or(self) -> Any:
        left = self._and()
        while self._accept("or", "||"):
            right = self._and()
            left = _k_or(_as_tri(left), _as_tri(right))
        return left

    def _and(self) -> Any:
        left = self._not()
        while self._accept("and", "&&"):
            right = self._not()
            left = _k_and(_as_tri(left), _as_tri(right))
        return left

    def _not(self) -> Any:
        if self._accept("not", "!"):
            v = _as_tri(self._not())
            return None if v is None else (not v)
        return self._cmp()

    def _cmp(self) -> Any:
        left = self._primary()
        t = self._peek()
        if t and t[0] == "op" and t[1] in ("==", "!=", "<", ">", "<=", ">=", "=~", "!~"):
            op = self._take()[1]
            if op in ("=~", "!~"):
                pattern = self._regex()
                if left is _UNKNOWN:
                    return None
                matched = re.fullmatch(pattern, str(left), re.DOTALL) is not None
                return matched if op == "=~" else not matched
            right = self._primary()
            return _compare(op, left, right)
        return left

    def _primary(self) -> Any:
        kind, val = self._take()
        if kind == "num":
            n = float(val)
            return int(n) if n.is_integer() and "." not in val else n
        if kind == "str":
            return val[1:-1]
        if kind == "op" and val == "(":
            v = self._or()
            if not self._accept(")"):
                raise UnsupportedCondition("missing )")
            return v
        if kind == "id":
            if val in ("true", "false"):
                return val == "true"
            index = None
            if self._accept("["):
                k, n = self._take()
                if k != "num" or not self._accept("]"):
                    raise UnsupportedCondition("only constant [n] indexes are supported")
                index = int(float(n))
            return self._lookup(val, index)
        raise UnsupportedCondition(f"unexpected token {val!r}")

    def _lookup(self, name: str, index: int | None) -> Any:
        if name not in self.cfg:
            return _UNKNOWN
        v = self.cfg[name]
        if isinstance(v, list):
            if index is None:
                index = 0
            return v[index] if index < len(v) else _UNKNOWN
        return v


class _Unknown:
    def __repr__(self) -> str:
        return "<unknown>"


_UNKNOWN = _Unknown()


def _as_tri(v: Any) -> Tri:
    if v is None or v is _UNKNOWN:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, int | float):
        return v != 0
    if isinstance(v, str):
        return v not in ("", "0")
    return None


def _k_and(a: Tri, b: Tri) -> Tri:
    if a is False or b is False:
        return False
    return None if (a is None or b is None) else True


def _k_or(a: Tri, b: Tri) -> Tri:
    if a is True or b is True:
        return True
    return None if (a is None or b is None) else False


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.rstrip("%"))
        except ValueError:
            return None
    return None


def _compare(op: str, a: Any, b: Any) -> Tri:
    if a is _UNKNOWN or b is _UNKNOWN:
        return None
    na, nb = _num(a), _num(b)
    if na is not None and nb is not None:
        x, y = na, nb
    else:
        if op not in ("==", "!="):
            return None
        x, y = str(a), str(b)
    return {
        "==": x == y,
        "!=": x != y,
        "<": x < y,  # type: ignore[operator]
        ">": x > y,  # type: ignore[operator]
        "<=": x <= y,  # type: ignore[operator]
        ">=": x >= y,  # type: ignore[operator]
    }[op]


def evaluate(expression: str, config: Mapping[str, Any]) -> Tri:
    """True / False, or None when the expression cannot be decided (unsupported syntax or a
    variable missing from ``config``)."""
    try:
        return _Parser(expression, config).parse()
    except (UnsupportedCondition, re.error, IndexError):
        return None
