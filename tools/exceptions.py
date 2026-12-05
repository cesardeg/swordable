"""Typed exception hierarchy for Sworcery localization build tools."""

from __future__ import annotations


class SworceryToolError(Exception):
    """Base exception for all expected build and packaging errors."""


class ValidationError(SworceryToolError):
    """Raised when CLI inputs, locale definitions, or required source files are invalid."""


class MissingDependencyError(SworceryToolError):
    """Raised when an external binary (7za/7z) or optional Python package is missing."""


class ArchiveError(SworceryToolError):
    """Raised when reading, updating, or indexing a ZIP/IPA/DAT archive fails."""
