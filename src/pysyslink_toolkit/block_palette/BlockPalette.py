"""
Organization of the available blocks in the categories shown on the block palette of the editor.

See default_block_palette.yaml for a description of the file format.
"""
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List

from pysyslink_toolkit.TextFileManager import load_yaml_file
from pysyslink_toolkit.logs import get_logger

log = get_logger("libraries")

DEFAULT_BLOCK_PALETTE_PATH = os.path.join(os.path.dirname(__file__), "default_block_palette.yaml")
UNCATEGORIZED_NAME = "Uncategorized"


@dataclass(frozen=True)
class BlockReference:
    library: str
    blockType: str

    def __str__(self) -> str:
        return f"{self.library}/{self.blockType}"


@dataclass
class BlockPaletteCategory:
    name: str
    blocks: List[BlockReference] = field(default_factory=list)
    subcategories: List["BlockPaletteCategory"] = field(default_factory=list)


@dataclass
class BlockPaletteConfig:
    categories: List[BlockPaletteCategory] = field(default_factory=list)
    hidden: List[BlockReference] = field(default_factory=list)


def _check_keys(data: Any, allowed_keys: tuple, where: str) -> None:
    if not isinstance(data, dict):
        raise ValueError(f"{where} must be a mapping, but got {type(data).__name__}")
    unknown_keys = [str(key) for key in data if key not in allowed_keys]
    if unknown_keys:
        raise ValueError(
            f"{where} has unknown keys: {', '.join(unknown_keys)}. Allowed keys: {', '.join(allowed_keys)}"
        )


def _get_list(data: Dict[str, Any], key: str, where: str) -> list:
    value = data.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"'{key}' of {where} must be a list, but got {type(value).__name__}")
    return value


def _parse_references(data: Dict[str, Any], key: str, where: str) -> List[BlockReference]:
    references: List[BlockReference] = []
    for value in _get_list(data, key, where):
        library, _, block_type = value.partition("/") if isinstance(value, str) else ("", "", "")
        if not library or not block_type:
            raise ValueError(f"'{key}' of {where} has an invalid block '{value}', expected 'library/BlockType'")
        reference = BlockReference(library, block_type)
        if reference not in references:
            references.append(reference)
    return references


def _parse_categories(data: Dict[str, Any], key: str, where: str, allow_subcategories: bool) -> List[BlockPaletteCategory]:
    allowed_keys = ("name", "blocks", "subcategories") if allow_subcategories else ("name", "blocks")
    categories: List[BlockPaletteCategory] = []
    for i, category in enumerate(_get_list(data, key, where)):
        _check_keys(category, allowed_keys, f"Item {i + 1} of '{key}' of {where}")
        name = category.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError(f"Item {i + 1} of '{key}' of {where} needs a name")
        if any(name == other.name for other in categories):
            raise ValueError(f"'{key}' of {where} has more than one item named '{name}'")
        category_where = f"category '{name}'"
        categories.append(BlockPaletteCategory(
            name=name,
            blocks=_parse_references(category, "blocks", category_where),
            subcategories=(
                _parse_categories(category, "subcategories", category_where, False) if allow_subcategories else []
            ),
        ))
    return categories


def parse_block_palette_config(block_palette_path: str | None = None) -> BlockPaletteConfig:
    """
    Load a block palette file, the one installed with the toolkit if no path is given.
    """
    path = block_palette_path or DEFAULT_BLOCK_PALETTE_PATH
    data = load_yaml_file(path)
    try:
        _check_keys(data, ("categories", "hidden"), "the block palette")
        return BlockPaletteConfig(
            categories=_parse_categories(data, "categories", "the block palette", True),
            hidden=_parse_references(data, "hidden", "the block palette"),
        )
    except ValueError as e:
        raise ValueError(f"Invalid block palette file '{path}': {e}") from e


def organize_block_palette(config: BlockPaletteConfig, available_blocks: List[BlockReference]) -> Dict[str, Any]:
    """
    Place the available blocks in the categories of the palette.

    Blocks that are not available are skipped, and so are the categories left empty. The available blocks
    not listed in any category are added to a last one, with a subcategory for each library.
    """
    available = list(dict.fromkeys(available_blocks))
    available_set = set(available)
    hidden = set(config.hidden)
    categorized = set()

    def serialize(category: BlockPaletteCategory, uncategorized: bool = False) -> Dict[str, Any]:
        blocks = []
        for reference in category.blocks:
            if reference not in available_set:
                log.debug("Block '%s' of palette category '%s' is not available, skipping it", reference, category.name)
                continue
            categorized.add(reference)
            blocks.append({
                "library": reference.library,
                "blockType": reference.blockType,
                "hidden": reference in hidden,
            })
        subcategories = [serialize(subcategory) for subcategory in category.subcategories]
        return {
            "name": category.name,
            "uncategorized": uncategorized,
            "blocks": blocks,
            "subcategories": [s for s in subcategories if s["blocks"]],
        }

    categories = [serialize(category) for category in config.categories]

    uncategorized_by_library: Dict[str, List[BlockReference]] = {}
    for reference in available:
        if reference not in categorized:
            uncategorized_by_library.setdefault(reference.library, []).append(reference)
    categories.append(serialize(
        BlockPaletteCategory(
            name=UNCATEGORIZED_NAME,
            subcategories=[
                BlockPaletteCategory(name=library, blocks=blocks)
                for library, blocks in uncategorized_by_library.items()
            ],
        ),
        uncategorized=True,
    ))

    return {"categories": [c for c in categories if c["blocks"] or c["subcategories"]]}
