#!/usr/bin/env python3
"""Remaps lowercase glyph coordinates to uppercase glyphs in BMFont XML (.fnt) descriptors."""

from __future__ import annotations

import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional, Sequence, Union

# (source_start_id, source_end_id, target_start_id)
UPPER_TO_LOWER_RANGES: tuple[tuple[int, int, int], ...] = (
    # Basic Latin A-Z (65-90) -> a-z (97-122)
    (65, 90, 97),
    # Latin-1 Supplement & Latin Extended-A uppercase -> lowercase
    (192, 214, 224),
    (216, 222, 248),
    (338, 338, 339),
    (352, 352, 353),
    (376, 376, 255),
    # Cyrillic uppercase -> lowercase
    (1024, 1039, 1104),
    (1040, 1071, 1072),
)


def copy_attributes(
    source: ET.ElementTree,
    id_range_start: int,
    id_range_end: int,
    new_id_range_start: int,
) -> int:
    """Copies glyph metric attributes (excluding `id`) across a single codepoint range in memory."""
    root = source.getroot()
    if root is None:
        raise ValueError("Invalid .fnt XML: missing root element.")

    chars_element = root.find("chars")
    if chars_element is None:
        raise ValueError("Invalid .fnt XML: missing <chars> element.")

    chars_by_id: dict[int, ET.Element] = {}
    for char_element in chars_element.findall("char"):
        raw_id = char_element.get("id")
        if raw_id is None:
            continue
        chars_by_id[int(raw_id)] = char_element

    updated = 0
    for char_id in range(id_range_start, id_range_end + 1):
        source_char = chars_by_id.get(char_id)
        if source_char is None:
            continue
        target_char_id = char_id - id_range_start + new_id_range_start
        target_char = chars_by_id.get(target_char_id)
        if target_char is None:
            continue

        for attr, value in source_char.attrib.items():
            if attr == "id":
                continue
            target_char.set(attr, value)
        updated += 1

    return updated


def patch_font_tree(
    source_tree: ET.ElementTree,
    ranges: Sequence[tuple[int, int, int]] = UPPER_TO_LOWER_RANGES,
) -> int:
    """Applies all uppercase-to-lowercase glyph remappings to `source_tree` in memory."""
    total_updated = 0
    for start_id, end_id, target_start_id in ranges:
        total_updated += copy_attributes(source_tree, start_id, end_id, target_start_id)
    return total_updated


def patch_font_file(
    source_file: Union[str, Path],
    target_file: Union[str, Path],
) -> int:
    """Parses `source_file`, remaps lowercase glyph coordinates in memory, and writes `target_file` once."""
    src_path = Path(source_file)
    dst_path = Path(target_file)
    if not src_path.is_file():
        raise FileNotFoundError(f"Source .fnt file not found: {src_path}")

    tree = ET.parse(src_path)
    updated_count = patch_font_tree(tree)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{dst_path.name}.",
        suffix=".tmp",
        dir=str(dst_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fp:
            tree.write(fp, encoding="utf-8", xml_declaration=True)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(tmp_path, dst_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise

    return updated_count


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print(
            "Usage: patch.py <source_file.fnt> <target_file.fnt>",
            file=sys.stderr,
        )
        return 1

    try:
        patch_font_file(args[0], args[1])
    except (OSError, ET.ParseError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
