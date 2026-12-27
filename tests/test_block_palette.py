import json

import pytest

from pysyslink_toolkit import api
from pysyslink_toolkit.block_palette.BlockPalette import (
    BlockReference,
    organize_block_palette,
    parse_block_palette_config,
)


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return str(path)


def names(category):
    return [block["blockType"] for block in category["blocks"]]


PALETTE = """
categories:
  - name: Basic
    blocks: [lib_a/Direct]
    subcategories:
      - name: Continuous
        blocks: [lib_a/Integrator, lib_b/Same, lib_a/NotInstalled]
      - name: Empty
        blocks: [lib_c/NotInstalled]
  - name: Also empty
    blocks: [lib_c/NotInstalled]
hidden: [lib_a/LowLevel]
"""


def test_blocks_are_organized(tmp_path):
    config = parse_block_palette_config(write(tmp_path / "palette.yaml", PALETTE))
    palette = organize_block_palette(config, [
        BlockReference("lib_a", "Integrator"),
        BlockReference("lib_a", "Direct"),
        BlockReference("lib_a", "LowLevel"),
        BlockReference("lib_a", "Same"),
        BlockReference("lib_b", "Same"),
        BlockReference("lib_d", "Other"),
        BlockReference("lib_d", "Other"),  # A library installed twice
    ])

    basic, uncategorized = palette["categories"]
    assert basic["name"] == "Basic" and not basic["uncategorized"]
    assert names(basic) == ["Direct"]
    assert [s["name"] for s in basic["subcategories"]] == ["Continuous"]
    assert basic["subcategories"][0]["blocks"] == [
        {"library": "lib_a", "blockType": "Integrator", "hidden": False},
        {"library": "lib_b", "blockType": "Same", "hidden": False},
    ]

    assert uncategorized["uncategorized"]
    assert {s["name"]: names(s) for s in uncategorized["subcategories"]} == {
        "lib_a": ["LowLevel", "Same"],
        "lib_d": ["Other"],
    }
    assert [b["hidden"] for b in uncategorized["subcategories"][0]["blocks"]] == [True, False]


@pytest.mark.parametrize("text, message", [
    ("categoriess: []", "unknown keys: categoriess"),
    ("categories: {}", "must be a list"),
    ("categories: [{blocks: []}]", "needs a name"),
    ("categories: [{name: A}, {name: A}]", "more than one item named 'A'"),
    ("categories: [{name: A, blocks: [Gain]}]", "invalid block 'Gain'"),
    ("categories: [{name: A, subcategories: [{name: B, subcategories: []}]}]", "unknown keys: subcategories"),
])
def test_invalid_palette(tmp_path, text, message):
    with pytest.raises(ValueError, match=message):
        parse_block_palette_config(write(tmp_path / "palette.yaml", text))


def test_default_palette():
    config = parse_block_palette_config()
    listed = [b for c in config.categories for s in [c, *c.subcategories] for b in s.blocks]
    assert len(listed) == len(set(listed))
    assert not set(listed) & set(config.hidden)


def test_api_uses_default_palette(tmp_path):
    config = write(tmp_path / "toolkit_config.yaml", "plugin_paths: []")
    palette = api.get_block_palette(config)
    json.dumps(palette)
    subcategories = {s["name"]: s for c in palette["categories"] for s in c["subcategories"]}
    assert "scope" in names(subcategories["Sinks"])
    assert "subsystem" in names(subcategories["Subsystems"])
    assert palette == api.get_block_palette(config, api.get_available_block_libraries_with_previews(config))


def test_api_uses_configured_palette(tmp_path, monkeypatch):
    # The path is relative to the configuration file, not to the working directory
    folder = tmp_path / "config"
    folder.mkdir()
    write(folder / "palette.yaml", "categories: [{name: Mine, blocks: [scope_library/scope]}]")
    config = write(folder / "toolkit_config.yaml", "plugin_paths: []\nblock_palette_path: ./palette.yaml")
    monkeypatch.chdir(tmp_path)
    category = api.get_block_palette(config)["categories"][0]
    assert category["name"] == "Mine" and names(category) == ["scope"]


def test_missing_palette_file(tmp_path):
    config = write(tmp_path / "toolkit_config.yaml", "plugin_paths: []\nblock_palette_path: none.yaml")
    with pytest.raises(FileNotFoundError):
        api.get_block_palette(config)
