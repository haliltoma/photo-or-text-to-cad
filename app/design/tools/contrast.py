#!/usr/bin/env python3
"""WCAG 2.x kontrast hesabı. tokens.css içindeki light-dark(#açık, #koyu) değerlerini okur.

Kullanım:  python3 contrast.py            -> markdown tablo (SPEC.md'ye yapıştırılır)
           python3 contrast.py --compact  -> özet tablo
           python3 contrast.py --check    -> eşik altında kalan varsa çıkış kodu 1
"""
import re
import sys
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "tokens.css"
text = CSS.read_text(encoding="utf-8")

TOK: dict[str, tuple[str, str]] = {}
for name, a, b in re.findall(r"--([\w-]+):\s*light-dark\(\s*(#[0-9a-fA-F]{6})\s*,\s*(#[0-9a-fA-F]{6})\s*\)", text):
    TOK[name] = (a.lower(), b.lower())
for name, ref in re.findall(r"--([\w-]+):\s*var\(--([\w-]+)\)", text):
    if ref in TOK:
        TOK[name] = TOK[ref]


def lin(c: float) -> float:
    c /= 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def lum(h: str) -> float:
    r, g, b = (int(h[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def ratio(a: str, b: str) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


TEXT, UI = 4.5, 3.0
pairs: list[tuple[str, str, str, float]] = []  # (grup, ön, arka, eşik)
for fg in ("text-primary", "text-secondary", "text-tertiary"):
    for bg in ("surface-canvas", "surface-panel", "surface-raised", "surface-sunken"):
        pairs.append(("Metin", fg, bg, TEXT))
pairs.append(("Metin", "text-primary", "surface-viewport", TEXT))
pairs.append(("Metin", "text-secondary", "surface-viewport", TEXT))
for s in ("passed", "failed", "waiting", "running", "unchecked", "skipped", "pending"):
    pairs.append(("Durum", f"status-{s}", "surface-panel", TEXT))
    pairs.append(("Durum", f"status-{s}", "surface-raised", TEXT))
    if s not in ("skipped", "pending"):
        pairs.append(("Durum", f"status-{s}", f"status-{s}-bg", TEXT))
pairs += [
    ("Vurgu", "accent", "surface-panel", TEXT),
    ("Vurgu", "accent", "surface-raised", TEXT),
    ("Vurgu", "text-on-accent", "accent", TEXT),
    ("Vurgu", "accent", "accent-subtle", TEXT),
    ("Arayüz", "focus-ring", "surface-panel", UI),
    ("Arayüz", "focus-ring", "surface-raised", UI),
    ("Arayüz", "line-strong", "surface-panel", UI),
    ("Arayüz", "line-strong", "surface-raised", UI),
    ("Arayüz", "dim-line", "surface-viewport", UI),
    ("Arayüz", "model-edge", "model-face", UI),
    ("Arayüz", "overhang-bad", "surface-viewport", UI),
]


def rows():
    for grp, fg, bg, need in pairs:
        for i, theme in enumerate(("açık", "koyu")):
            f, b = TOK[fg][i], TOK[bg][i]
            r = ratio(f, b)
            yield grp, fg, bg, theme, f, b, r, need


if __name__ == "__main__":
    bad = [r for r in rows() if r[6] < r[7]]
    if "--check" in sys.argv:
        for r in bad:
            print("DÜŞÜK", r)
        sys.exit(1 if bad else 0)
    if "--compact" in sys.argv:
        g: dict = {}
        for grp, fg, bg, theme, f, b, r, need in rows():
            e = g.setdefault((fg, need), {"bg": [], "açık": 9e9, "koyu": 9e9})
            e["bg"].append(bg.replace("surface-", "").replace("status-", ""))
            e[theme] = min(e[theme], r)
        print("| Ön plan token | En kötü arka plan üzerinde: açık | koyu | Eşik | Sınanan zeminler |")
        print("|---|---|---|---|---|")
        for (fg, need), e in g.items():
            print(f"| `{fg}` | {e['açık']:.2f} | {e['koyu']:.2f} | {need:g} | {', '.join(dict.fromkeys(e['bg']))} |")
        print(f"\n{len(g)} ön plan, {len(pairs)} çift, {len(bad)} eşik altı.")
        sys.exit(0)
    print("| Grup | Ön plan | Arka plan | Açık | Koyu | Eşik |")
    print("|---|---|---|---|---|---|")
    by: dict = {}
    for grp, fg, bg, theme, f, b, r, need in rows():
        by.setdefault((grp, fg, bg, need), {})[theme] = r
    for (grp, fg, bg, need), v in by.items():
        ok = all(x >= need for x in v.values())
        print(f"| {grp} | `{fg}` | `{bg}` | {v['açık']:.2f} | {v['koyu']:.2f} | {need:g}{'' if ok else ' KALDI'} |")
    print(f"\n{len(by)} çift, {len(bad)} eşik altı.")
