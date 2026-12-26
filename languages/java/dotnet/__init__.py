"""The runtime class dotnet.DotNet, written into every Java project translated from C#."""

from __future__ import annotations

from functools import cache
from pathlib import Path

RUNTIME_PATH = "dotnet/DotNet.java"


@cache
def runtime_source() -> str:
    return Path(__file__).with_name("DotNet.java").read_text(encoding="utf-8")
