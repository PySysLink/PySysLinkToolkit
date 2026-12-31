import subprocess
import sys
from pathlib import Path
from typing import Callable

from pysyslink_toolkit.logs import get_log_options, get_logger

log = get_logger("run")


class SimulationError(RuntimeError):
    """The simulation engine failed. The reason is in its own messages."""


async def simulate_system(
    system_yaml_path: str,
    sim_options_yaml_path: str,
    display_callback: Callable = None
) -> str:
    """
    Simulate a system with the PySysLinkBase command, that writes directly to the standard output and error of this process.

    Args:
        system_yaml_path: Path to the system YAML file.
        sim_options_yaml_path: Path to the simulation options YAML file.
        display_callback: Function called as display is updated: (block_id, time, value).
    """
    command = ["PySysLinkBase", *get_log_options().get_engine_arguments(), str(system_yaml_path), str(sim_options_yaml_path)]
    log.debug("Command: %s", command)

    # What was printed until now has to be before the output of the simulation
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        return_code = subprocess.run(command, cwd=Path(system_yaml_path).parent).returncode
    except FileNotFoundError as error:
        if error.filename != command[0]:
            raise
        raise SimulationError(
            "The simulation engine is not installed: the command PySysLinkBase was not found. "
            "Install the package PySysLinkBaseBundle: https://pysyslink.readthedocs.io/en/latest/installation.html"
        ) from None
    if return_code != 0:
        reason = f"signal {-return_code}" if return_code < 0 else f"exit code {return_code}"
        raise SimulationError(f"The simulation failed, PySysLinkBase ended with {reason}")
    return "Done"
