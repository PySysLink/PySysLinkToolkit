import argparse
import asyncio
import json
import os
import subprocess
import sys

from pysyslink_toolkit.api import (
    CompilationError,
    compile_system,
    compile_and_run_simulation
)
from pysyslink_toolkit.submodels.Submodel import is_submodel_file
from pysyslink_toolkit.logs import TOPICS, LogOptions, configure_logging, get_logger

config_log = get_logger("config")
run_log = get_logger("run")


def resolve_absolute_path(path: str, base_dir: str | None = None) -> str:
    """
    Resolve a path to an absolute normalized path.
    If relative, resolve against base_dir (or cwd if omitted).
    """
    if os.path.isabs(path):
        return os.path.normpath(path)

    if base_dir is None:
        base_dir = os.getcwd()

    return os.path.normpath(
        os.path.abspath(
            os.path.join(base_dir, path)
        )
    )

def get_simulation_configuration_path(pslkPath: str):
    """
    Load the simulation configuration from the given PSLK path.
    """
    with open(pslkPath, "r") as f:
        system_json = json.load(f)

    sim_config_path = system_json.get("simulation_configuration", [])
    config_log.debug("Simulation configuration path: %s", sim_config_path)

    pslk_dir = os.path.dirname(pslkPath)
    
    return resolve_absolute_path(
        sim_config_path,
        pslk_dir
    )

def get_toolkit_config_path(pslkPath: str) -> str:
    """
    Get the toolkit configuration path from the PSLK file.
    """
    with open(pslkPath, "r") as f:
        try:
            system_json = json.load(f)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Invalid PSLK file format: {e}") from e

    toolkit_config_path = system_json.get("toolkit_configuration_path", None)

    if toolkit_config_path is None or toolkit_config_path == "":
        raise RuntimeError(
            "No toolkit_configuration_path in PSLK"
        )
    
    pslk_dir = os.path.dirname(pslkPath)

    return resolve_absolute_path(
        toolkit_config_path,
        pslk_dir
    )


def get_output_yaml_path(pslk_path: str) -> str:
    base, ext = os.path.splitext(pslk_path)

    if ext.lower() == ".pslk":
        return base + "_low_level_system.yaml"

    return pslk_path + "_low_level_system.yaml"

class ListTopicsAction(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        print("Topics of the toolkit:")
        for topic, description in TOPICS.items():
            print(f"  toolkit/{topic}: {description}")
        sys.stdout.flush()
        try:
            subprocess.run(["PySysLinkBase", "--list-log-topics"])
        except FileNotFoundError:
            print("The topics of the engine are not shown, as PySysLinkBase is not installed")
        parser.exit()


def add_log_arguments(parser: argparse.ArgumentParser):
    """The same ones as PySysLinkBase"""
    group = parser.add_argument_group("log messages").add_mutually_exclusive_group()
    group.add_argument(
        "--log-level", choices=["silent", "error", "warning"], default="warning", help="messages to show in the standard error (default: warning)")
    group.add_argument(
        "--verbose", metavar="TOPICS", help="show also the debug messages of these topics, separated by commas. See pysyslink --list-log-topics")
    group.add_argument("--extra-verbose", action="store_true", help="show all the messages")


def get_log_options(args: argparse.Namespace) -> LogOptions:
    if args.extra_verbose:
        return LogOptions("extra-verbose")
    if args.verbose is not None:
        return LogOptions("verbose", tuple(topic for topic in args.verbose.split(",") if topic))
    return LogOptions(args.log_level)


def run_command(args: argparse.Namespace):
    pslk_path = resolve_absolute_path(args.pslk)
    if is_submodel_file(pslk_path):
        raise RuntimeError(f"'{args.pslk}' is a submodel, that can only be simulated as part of a model")
    toolkit_path = get_toolkit_config_path(pslk_path)
    output_yaml = get_output_yaml_path(pslk_path)

    if args.command == "compile":
        if compile_system(toolkit_path, pslk_path, output_yaml) != "success":
            sys.exit(1)
    elif args.command == "run":
        sim_config = get_simulation_configuration_path(pslk_path)
        asyncio.run(compile_and_run_simulation(toolkit_path, pslk_path, output_yaml, sim_config))


def main():
    parser = argparse.ArgumentParser(prog="pysyslink")
    parser.add_argument("--list-log-topics", action=ListTopicsAction, nargs=0, help="show the topics for --verbose, and exit")
    subparsers = parser.add_subparsers(
        dest="command",
        required=True
    )
    for command in ("compile", "run"):
        command_parser = subparsers.add_parser(command)
        command_parser.add_argument("pslk")
        add_log_arguments(command_parser)

    args = parser.parse_args()
    configure_logging(get_log_options(args))
    try:
        run_command(args)
    except CompilationError:
        sys.exit(1)  # It is already in the log
    except Exception as e:
        run_log.error("%s", e if isinstance(e, RuntimeError) else f"{type(e).__name__}: {e}")
        run_log.debug("Details of the error:", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
