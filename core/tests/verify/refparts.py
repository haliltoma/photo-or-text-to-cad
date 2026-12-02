"""Reference parts from ``bench/reference`` built with the real build123d kernel, in-process.

The reference scripts are the independent ground truth of the line evaluation: each part has a
known hole position, mouth and slot. ``build_part`` returns the same objects the backend
hands the verifier (measurements, features, an STL) without going through the sandbox.
"""

from __future__ import annotations

import importlib.util
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import pytest

from cadai_core.backends import _w_analyze as W
from cadai_core.backends.api import Feature, Measurements
from cadai_core.brief import (
    DesignBrief,
    Dim,
    Expectations,
    Placement,
    PrintIntent,
    Source,
)
from cadai_core.contracts import Route

REFERENCE_DIR = Path(__file__).resolve().parents[3] / "bench" / "reference"

NAMES = {
    "04": "04-cable-clip",
    "06": "06-countersunk-plate",
    "21": "21-living-hinge-plate",
    "22": "22-insert-boss-plate",
    "24": "24-m3-countersunk-plate",
    "25": "25-chain-fillet-block",
}


@dataclass(frozen=True)
class Part:
    measurements: Measurements
    features: tuple[Feature, ...]
    stl: Path
    shape: object


_LOCK = threading.Lock()
_CACHE: dict[tuple, Part] = {}


def _load(name: str):
    if not REFERENCE_DIR.is_dir():
        pytest.skip("bench/reference is not available")
    if str(REFERENCE_DIR) not in sys.path:
        sys.path.insert(0, str(REFERENCE_DIR))
    spec = importlib.util.spec_from_file_location(f"_ref_{name}", REFERENCE_DIR / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_part(num: str, out_dir: Path, **kw) -> Part:
    key = (num, tuple(sorted(kw.items())))
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None:
            return hit
        mod = _load(NAMES[num])
        shape = mod.build(**kw)
        stl = out_dir / f"{num}-{abs(hash(key)) % 10**8}.stl"
        mesh = W.stl_from_shape(shape, str(stl), 0.01, 0.1)
        meas = Measurements(**W.measure_shape(shape, W.mesh_is_watertight(mesh)))
        feats = tuple(Feature(**f) for f in W.extract_features(shape))
        part = Part(meas, feats, stl, shape)
        _CACHE[key] = part
        return part


def user(v: float, tol: float = 0.2) -> Dim:
    return Dim(value=v, tol=tol, source=Source.USER)


def brief_of(size, bbox_min, **ex_kw) -> DesignBrief:
    ex = Expectations(size=tuple(user(s) for s in size), bbox_min=bbox_min, **ex_kw)
    return DesignBrief(
        title="reference part",
        summary="Reference part.",
        route=Route.PARAMETRIC,
        placement=Placement(description="as built"),
        expectations=ex,
        intent=PrintIntent(purpose="test"),
    )
