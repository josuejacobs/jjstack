"""Target generator registry."""

from __future__ import annotations

from .agy import AgyTarget
from .base import TargetGenerator
from .claude_code import ClaudeCodeTarget

TARGETS: dict[str, TargetGenerator] = {
    "agy": AgyTarget(),
    "claude-code": ClaudeCodeTarget(),
}


def get_target(name: str) -> TargetGenerator:
    if name not in TARGETS:
        available = ", ".join(sorted(TARGETS))
        raise KeyError(f"Unknown target {name!r}. Available targets: {available}")
    return TARGETS[name]


__all__ = ["AgyTarget", "ClaudeCodeTarget", "TARGETS", "TargetGenerator", "get_target"]
