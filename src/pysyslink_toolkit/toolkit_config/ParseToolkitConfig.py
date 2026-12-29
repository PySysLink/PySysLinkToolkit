import os

from dacite import from_dict
from pysyslink_toolkit.Installation import get_plugins_folder
from pysyslink_toolkit.TextFileManager import load_yaml_file
from pysyslink_toolkit.toolkit_config.ToolkitConfig import ToolkitConfig


def parse_toolkit_config(toolkit_config_file: str | None) -> ToolkitConfig:
    """
    Load the toolkit configuration. Its relative paths are relative to the configuration file.
    The file and all its values are optional. By default, the plugins are the ones installed with the simulation engine.
    """
    if not toolkit_config_file:
        return ToolkitConfig(plugin_paths=[get_plugins_folder()])
    values = {key: value for key, value in load_yaml_file(toolkit_config_file, can_be_empty=True).items() if value is not None}
    config = from_dict(data_class=ToolkitConfig, data={"plugin_paths": [get_plugins_folder()], **values})

    config_dir = os.path.dirname(os.path.abspath(toolkit_config_file))

    def resolve(path: str) -> str:
        return os.path.abspath(os.path.join(config_dir, os.path.expanduser(path)))

    config.plugin_paths = [resolve(path) for path in config.plugin_paths]
    if config.block_palette_path:
        config.block_palette_path = resolve(config.block_palette_path)
    return config
