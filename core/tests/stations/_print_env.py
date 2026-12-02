"""The shared rig of the print-station tests: an engine with the real build, the REAL OrcaSlicer
(shared test home) and a mesh-based analyzer, plus the helpers to drive it."""

from __future__ import annotations

from pathlib import Path

from cadai_core.contracts import StationId
from cadai_core.printing import PrintSetup
from cadai_core.stations._print_io import SlicerNotReady
from cadai_core.stations.feedback import FeedbackStation
from cadai_core.stations.print_store import PrintStore
from cadai_core.stations.printability import PrintabilityStation
from cadai_core.stations.slice import SliceStation

from ._print_support import SimpleAnalyzer, WrappedBackend, pick_setup
from ._y_support import GOLDEN, Rig

S = StationId


class Provider:
    """A slicer provider the test can break."""

    def __init__(self, backend: WrappedBackend) -> None:
        self.backend: WrappedBackend | None = backend
        self.why = "etkin sürüm yok"

    def __call__(self) -> WrappedBackend:
        if self.backend is None:
            raise SlicerNotReady(self.why)
        return self.backend


class Env:
    """Everything a print test shares: the store, the analyzer, the provider, the rig."""

    def __init__(self, tmp_path: Path, slicer_backend, store, clock, backend, brief) -> None:
        self.wrapped = WrappedBackend(slicer_backend)
        self.provider = Provider(self.wrapped)
        self.analyzer = SimpleAnalyzer()
        self.print_store = PrintStore(tmp_path / "printdata")
        self.setup = pick_setup(slicer_backend, "prusa")
        self.rig = Rig(
            store,
            clock,
            backend,
            override={
                S.PRINTABILITY: PrintabilityStation(
                    self.provider, self.analyzer, store=self.print_store
                ),
                S.SLICE: SliceStation(self.provider),
                S.FEEDBACK: FeedbackStation(self.provider),
            },
        )
        self.rig.start(brief)

    def to_printability(self) -> None:
        self.rig.drive_to_visual(GOLDEN)
        self.rig.submit_verdict()
        self.rig.advance()

    def status(self, sid: StationId) -> str:
        return self.rig.status(sid)

    def check(self, sid: StationId, cid: str):
        gate = self.rig.latest(sid).gate
        assert gate is not None
        return next(c for c in gate.checks if c.id == cid)

    def confirm(self) -> None:
        """The user answers the setup card with its first option."""
        run = self.rig.run
        assert run.status.value == "waiting_user", run.status
        self.rig.answer_questions()

    def to_slice(self, *, setup: PrintSetup | None = None) -> None:
        self.print_store.save_setup(setup or self.setup)
        self.to_printability()
        self.confirm()


def finish(env: Env) -> None:
    """Confirm the setup and accept the feedback question if there is one."""
    env.to_slice()
    run = env.rig.run
    while run.status.value == "waiting_user":
        run = env.rig.answer_questions()
