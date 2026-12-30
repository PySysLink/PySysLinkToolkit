"""
The options of the simulations. All of them are described in default_simulation_options.yaml, with their default values.
"""
import os
import re
from pathlib import Path
from typing import Any, Dict

import yaml

from pysyslink_toolkit.ConfigurationFiles import SIMULATION_OPTIONS, get_configuration_file
from pysyslink_toolkit.Installation import get_plugins_folder
from pysyslink_toolkit.logs import get_logger

log = get_logger("config")

DEFAULT_OPTIONS_PATH = Path(__file__).with_name("default_simulation_options.yaml")


class _TextLoader(yaml.BaseLoader):
    """
    Reads the values as they are written, as the simulation engine gives them their type. As numbers, the version 3.10 of
    Python would be 3.1.
    """


_TextLoader.add_implicit_resolver("tag:yaml.org,2002:null", re.compile(r"^(?:~|null|Null|NULL|)$"), ["~", "n", "N", ""])
_TextLoader.add_constructor("tag:yaml.org,2002:null", lambda loader, node: None)


def _read_options(path: str | Path) -> Dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            options = yaml.load(f, _TextLoader)
    except OSError as e:
        raise RuntimeError(f"The simulation options '{path}' could not be read: {e.strerror}") from e
    except yaml.YAMLError as e:
        raise RuntimeError(f"The simulation options '{path}' are not valid YAML: {e}") from e
    if options is None:
        return {}
    if not isinstance(options, dict):
        raise RuntimeError(f"The simulation options '{path}' have to be a list of 'name: value'")
    for name in ("SolversConfiguration", "PluginConfiguration"):
        if not isinstance(options.get(name) or {}, dict):
            raise RuntimeError(f"'{name}' has to be a list of 'name: value', in the simulation options '{path}'")
    return options


def _merge(defaults: Dict[str, Any], values: Dict[str, Any] | None) -> Dict[str, Any]:
    """The values that are not given, or that are empty, are the default ones. The ones without any value are removed."""
    merged = {**defaults, **{name: value for name, value in (values or {}).items() if value is not None}}
    return {name: value for name, value in merged.items() if value is not None}


def load_simulation_options(options_path: str | None, pslk_path: str) -> Dict[str, Any]:
    """
    All the options to simulate a model, with the default values of the ones that are not in its file, that is optional.
    """
    defaults = _read_options(DEFAULT_OPTIONS_PATH)
    options = _read_options(options_path) if options_path else {}
    for name in options:
        if name not in defaults:
            log.warning("The simulation option '%s' of '%s' does not exist, and it is ignored", name, options_path)

    plugins_folder = get_plugins_folder()
    defaults["OutputJsonFile"] = f"{Path(pslk_path).stem}_simulation_output.json"
    defaults["PluginDirs"] = [os.path.join(plugins_folder, "block_type_supports")]
    defaults["PluginConfiguration"]["BasicCppSupport/libraryPluginPath[string]"] = plugins_folder

    solvers = options.get("SolversConfiguration") or {}
    default_solver = defaults["SolversConfiguration"]["default"]
    return {
        **_merge(defaults, options),
        "SolversConfiguration": {name: _merge(default_solver, solvers.get(name)) for name in ("default", *solvers)},
        "PluginConfiguration": _merge(defaults["PluginConfiguration"], options.get("PluginConfiguration")),
    }


def get_output_path(system: Dict[str, Any], pslk_path: str) -> str:
    """The file with the results that the scopes show, given the content of the model. It may not exist."""
    options = load_simulation_options(get_configuration_file(system, SIMULATION_OPTIONS, pslk_path), pslk_path)
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(pslk_path)), options["OutputJsonFile"]))
