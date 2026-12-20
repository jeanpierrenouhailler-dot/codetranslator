"""Behavioural validation of a translation, executed only inside the sandbox."""

from .validator import ValidationCancelled, validate_translation

__all__ = ["ValidationCancelled", "validate_translation"]
