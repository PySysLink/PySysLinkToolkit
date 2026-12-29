"""
The optional files of a model: its simulation options, its initialization script and the configuration of the toolkit.
"""
import os
from typing import Any, Dict

SIMULATION_OPTIONS = "simulation_configuration"
INITIALIZATION_SCRIPT = "initialization_python_script_path"
TOOLKIT_CONFIGURATION = "toolkit_configuration_path"

# The files with these names, in the folder of the model, are used if it does not select other ones. The editor has them too.
RESERVED_NAMES = {
    SIMULATION_OPTIONS: "simulation_options.yaml",
    INITIALIZATION_SCRIPT: "init_script.py",
    TOOLKIT_CONFIGURATION: "toolkit_config.yaml",
}


def get_configuration_file(system: Dict[str, Any], key: str, pslk_path: str) -> str | None:
    """
    The path of one of the files of a model, given the content of the model: the selected one, that may not exist, or the one
    with the reserved name. It is None if there is not any.
    """
    directory = os.path.dirname(os.path.abspath(pslk_path))
    if system.get(key):
        return os.path.normpath(os.path.join(directory, system[key]))
    path = os.path.join(directory, RESERVED_NAMES[key])
    return path if os.path.isfile(path) else None
