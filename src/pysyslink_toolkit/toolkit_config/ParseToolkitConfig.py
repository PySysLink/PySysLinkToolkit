import os

from dacite import from_dict, Config
from pysyslink_toolkit.TextFileManager import load_yaml_file
from pysyslink_toolkit.toolkit_config.ToolkitConfig import ToolkitConfig


def parse_toolkit_config(toolkit_config_file: str | None) -> ToolkitConfig:
    """
    Load the toolkit configuration. Its relative paths are relative to the configuration file.
    Without a file, only the plugins of the default folders are used.
    """
    if toolkit_config_file is None:
        return ToolkitConfig(plugin_paths=[])
    data = load_yaml_file(toolkit_config_file)
    config = from_dict(data_class=ToolkitConfig, data=data)

    config_dir = os.path.dirname(os.path.abspath(toolkit_config_file))

    def resolve(path: str) -> str:
        return os.path.abspath(os.path.join(config_dir, os.path.expanduser(path)))

    config.plugin_paths = [resolve(path) for path in config.plugin_paths]
    if config.block_palette_path:
        config.block_palette_path = resolve(config.block_palette_path)
    return config
