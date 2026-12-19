"""Language adapters package and compatibility matrix."""

from .base import AdapterCapabilities, AdapterStatus, LanguageAdapter
from .registry import CompatibilityEntry, CompatibilityMatrix, LanguageRegistry

__all__ = [
    "AdapterCapabilities",
    "AdapterStatus",
    "LanguageAdapter",
    "CompatibilityEntry",
    "CompatibilityMatrix",
    "LanguageRegistry",
]
