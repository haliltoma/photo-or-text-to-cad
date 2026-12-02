"""Numeric verification station (NUMERIC_VERIFY): the model against the brief's numbers."""

from .numeric import verify_numeric
from .suggest import suggest_expectations

__all__ = ["suggest_expectations", "verify_numeric"]
