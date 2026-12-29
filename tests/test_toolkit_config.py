import os

from pysyslink_toolkit import api
from pysyslink_toolkit.toolkit_config.ParseToolkitConfig import parse_toolkit_config


def test_paths_are_relative_to_the_configuration_file(tmp_path, monkeypatch):
    folder = tmp_path / "config"
    folder.mkdir()
    config = folder / "toolkit_config.yaml"
    config.write_text(
        "plugin_paths: [../plugins, ./more, /absolute/plugins, ~/plugins]\nblock_palette_path: palette.yaml",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    for path in (str(config), os.path.join("config", "toolkit_config.yaml")):
        parsed = parse_toolkit_config(path)
        assert parsed.plugin_paths == [
            str(tmp_path / "plugins"),
            str(folder / "more"),
            "/absolute/plugins",
            os.path.expanduser("~/plugins"),
        ]
        assert parsed.block_palette_path == str(folder / "palette.yaml")


def test_plugins_are_found_from_any_directory(tmp_path, monkeypatch):
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "toolkit_config.yaml")
    monkeypatch.chdir(tmp_path)
    libraries = [library.name for library in api.get_available_block_libraries(config_path)]
    assert "dummy_library" in libraries and "neuron_library" in libraries


def test_default_plugins_are_the_ones_of_the_installation(tmp_path, monkeypatch):
    simulator = tmp_path / "bin" / "PySysLinkBase"
    plugins = tmp_path / "lib" / "pysyslink_plugins"
    for folder in (simulator.parent, plugins):
        folder.mkdir(parents=True)
    simulator.touch(0o755)
    monkeypatch.setenv("PATH", str(simulator.parent))
    config = tmp_path / "toolkit_config.yaml"

    assert parse_toolkit_config(None).plugin_paths == [str(plugins)]
    assert parse_toolkit_config("").plugin_paths == [str(plugins)]
    for text in ("", "plugin_paths:", "block_palette_path: palette.yaml"):
        config.write_text(text)
        assert parse_toolkit_config(str(config)).plugin_paths == [str(plugins)]
    config.write_text("plugin_paths: []")
    assert parse_toolkit_config(str(config)).plugin_paths == []
    assert "subsystems_library" in [library.name for library in api.get_available_block_libraries(None)]
