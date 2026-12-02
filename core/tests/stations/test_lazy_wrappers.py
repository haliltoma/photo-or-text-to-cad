"""A lazy wrapper must pass on EVERY method of the contract it stands in for.

The daemon's ``LazyGeometryBackend`` once hid ``render_sheet``: the real line crashed on a method
the unit tests never reached. These tests walk the abstract class by reflection, so a method
added to the contract later fails here instead of in a real run.
"""

from __future__ import annotations

import inspect
from unittest.mock import MagicMock

import pytest

from cadai_core.backends.api import GeometryBackend, SlicerBackend
from cadai_core.slicer import OrcaSlicerBackend
from cadai_core.stations import LazyGeometryBackend, PrintEnv
from cadai_core.stations._print_io import SlicerNotReady


def public_methods(cls: type) -> list[str]:
    return sorted(
        n
        for n, v in inspect.getmembers(cls)
        if not n.startswith("_") and (inspect.isfunction(v) or isinstance(v, property))
    )


@pytest.mark.parametrize("name", public_methods(GeometryBackend))
def test_the_lazy_geometry_backend_forwards_every_method(name: str) -> None:
    member = getattr(GeometryBackend, name)
    if isinstance(member, property):
        pytest.skip("a property of the base class is derived from the methods tested here")
    assert name in vars(LazyGeometryBackend), f"{name} is not overridden: it would not be forwarded"
    inner = MagicMock(spec=GeometryBackend)
    lazy = LazyGeometryBackend()
    lazy._backend = inner  # the real one is built on first use; here it is a recorder
    params = [
        p
        for p in inspect.signature(member).parameters.values()
        if p.name != "self"
        and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        and p.default is p.empty
    ]
    args = [object() for _ in params]
    getattr(lazy, name)(*args)
    forwarded = getattr(inner, name)
    assert forwarded.call_count == 1, f"{name} did not reach the inner backend"
    assert list(forwarded.call_args.args)[: len(args)] == args


def test_the_lazy_backend_keeps_the_optional_capabilities_visible() -> None:
    lazy = LazyGeometryBackend()
    assert lazy.supports_render_sheet is True  # derived from the override, not from the inner one
    assert set(lazy.capabilities) >= {"step", "stl", "glb", "section_render"}


@pytest.mark.parametrize("name", public_methods(SlicerBackend))
def test_the_orca_backend_implements_the_whole_slicer_contract(name: str) -> None:
    assert callable(getattr(OrcaSlicerBackend, name))


def test_the_extras_the_stations_ask_for_exist_on_the_real_backend() -> None:
    """The stations look these up with getattr and fall back when they are missing; the fallback
    is less exact, so the real backend must have them."""
    for name in ("compatibility", "compatible_profiles"):
        assert callable(getattr(OrcaSlicerBackend, name)), name


def test_the_print_environment_hands_out_the_backend_itself_not_a_stand_in(tmp_path) -> None:
    marker = object()
    manager = MagicMock()
    manager.backend.return_value = marker
    env = PrintEnv(tmp_path, manager=manager)
    assert env.slicer_provider() is marker  # no wrapper that could forget a method
    manager.backend.side_effect = OSError("disk")
    with pytest.raises(SlicerNotReady, match="disk"):
        env.slicer_provider()


def test_the_manager_is_created_only_when_first_needed(tmp_path) -> None:
    env = PrintEnv(tmp_path)
    assert env._manager is None  # the daemon starts without importing the slicer
    with pytest.raises(SlicerNotReady):
        env.slicer_provider()  # nothing installed in an empty data directory
    assert env._manager is not None
