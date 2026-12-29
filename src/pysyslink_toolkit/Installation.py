import shutil
from pathlib import Path


def get_plugins_folder() -> str:
    """The folder with the plugins that are installed with the simulation engine"""
    simulator = shutil.which("PySysLinkBase")
    prefixes = [Path(simulator).resolve().parent.parent] if simulator else []
    prefixes += [Path("/usr/local"), Path("/usr"), Path.home() / ".local"]
    folders = [prefix / "lib" / "pysyslink_plugins" for prefix in prefixes]
    return str(next((folder for folder in folders if folder.is_dir()), folders[0]))
