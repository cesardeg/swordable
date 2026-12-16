"""Drop TSV rows on copy when a column equals a given value.

A `DropRule` applies only when its platform and filename match (`None` means any).
Comparisons match the entire cell (never substrings) and preserve original line endings.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence, Union

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DropRule:
    """Declarative rule to omit rows matching specific column values on target platforms."""

    column: Union[str, int]
    values: tuple[str, ...]
    platforms: Optional[tuple[str, ...]] = None
    filenames: Optional[tuple[str, ...]] = None
    reason: str = ""

    def applies(self, platform: str, filename: str) -> bool:
        if self.platforms is not None and platform not in self.platforms:
            return False
        if self.filenames is not None and filename not in self.filenames:
            return False
        return True


# iOS builds ("mobile") lack `Logos/DolbyDigital` and `Logos/DigitalSurround` in `sprites/logos`;
# keeping those credit lines crashes the game on iOS. Desktop builds ("desktop") retain them.
DROP_RULES: tuple[DropRule, ...] = (
    DropRule(
        column="portrait",
        values=("Logos/DolbyDigital", "Logos/DigitalSurround"),
        platforms=("mobile",),
        filenames=("dialog.tsv",),
        reason="portrait sprite is missing on iOS and crashes the credits",
    ),
)


def rules_for(
    platform: str,
    filename: str,
    rules: Sequence[DropRule] = DROP_RULES,
) -> list[DropRule]:
    return [rule for rule in rules if rule.applies(platform, filename)]


def _encode(value: Union[str, bytes]) -> bytes:
    return value.encode("utf-8") if isinstance(value, str) else value


def _column_index(headers: Sequence[bytes], column: Union[str, int]) -> int:
    if isinstance(column, int):
        if column < 0 or column >= len(headers):
            raise ValueError(
                f"Column index {column} is outside the header ({len(headers)} columns)"
            )
        return column
    name = _encode(column)
    if name not in headers:
        raise ValueError(f"Column {column!r} is not in the header")
    return headers.index(name)


def filter_tsv(
    data: bytes,
    rules: Sequence[DropRule],
) -> tuple[bytes, dict[DropRule, int]]:
    """Filters raw TSV bytes according to `rules`, preserving original line endings."""
    lines = data.splitlines(keepends=True)
    counts: dict[DropRule, int] = {rule: 0 for rule in rules}
    if not lines or not rules:
        return data, counts

    headers = lines[0].rstrip(b"\r\n").split(b"\t")
    resolved = [
        (rule, _column_index(headers, rule.column), {_encode(v) for v in rule.values})
        for rule in rules
    ]

    kept = [lines[0]]
    for line in lines[1:]:
        cells = line.rstrip(b"\r\n").split(b"\t")
        matched: Optional[DropRule] = None
        for rule, index, values in resolved:
            if index < len(cells) and cells[index] in values:
                matched = rule
                break
        if matched is None:
            kept.append(line)
        else:
            counts[matched] += 1
    return b"".join(kept), counts


def copy_with_rules(
    source_path: Path,
    dest_path: Path,
    platform: str,
    filename: str,
    *,
    rules: Sequence[DropRule] = DROP_RULES,
) -> int:
    """Copies `source_path` to `dest_path`, applying any matching TSV `DropRule`s."""
    active_rules = rules_for(platform, filename, rules=rules)
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    if not active_rules:
        shutil.copy2(source_path, dest_path)
        return 0

    filtered, counts = filter_tsv(source_path.read_bytes(), active_rules)
    dest_path.write_bytes(filtered)
    shutil.copymode(source_path, dest_path)

    removed = 0
    for rule, count in counts.items():
        if not count:
            continue
        removed += count
        values = ", ".join(rule.values)
        detail = f": {rule.reason}" if rule.reason else ""
        logger.info(
            "Removed %d row(s) from %s where %s is %s for platform '%s'%s",
            count,
            filename,
            rule.column,
            values,
            platform,
            detail,
        )
    return removed
