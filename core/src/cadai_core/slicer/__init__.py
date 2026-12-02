"""Managed OrcaSlicer backend and profile library (PRD K1-K4, K12).

Entry points: ``SlicerManager`` (download, smoke-test, activate, roll back) and
``OrcaSlicerBackend`` (the ``SlicerBackend`` implementation; ``manager.backend()`` builds one
for the active version). See README.md in this package.
"""

from .manager import SlicerManager
from .orca import OrcaSlicerBackend
from .overrides import ALLOWED as ALLOWED_OVERRIDES
from .overrides import OverrideError
from .profiles import Compatibility, ProfileLibrary

__all__ = [
    "ALLOWED_OVERRIDES",
    "Compatibility",
    "OrcaSlicerBackend",
    "OverrideError",
    "ProfileLibrary",
    "SlicerManager",
]
