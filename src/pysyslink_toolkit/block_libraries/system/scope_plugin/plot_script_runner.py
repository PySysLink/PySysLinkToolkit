"""Runs the plot script of a scope in its own process.

    python plot_script_runner.py RESULT_FILE < request.json

Writes {"html": ...} or {"error": ...} to RESULT_FILE.
"""
import json
import os
import runpy
import sys
import threading
import traceback
import warnings
from types import SimpleNamespace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from plot_html import figure_to_html
from plot_style import get_style

SCRIPT_NAME = "<plot script>"


def describe_error(error: BaseException, script: str) -> str:
    message = "".join(traceback.format_exception_only(type(error), error)).strip()
    if isinstance(error, SyntaxError) and error.filename == SCRIPT_NAME:
        line = error.lineno
        message = f"{type(error).__name__}: {error.msg}"
    else:
        lines = [
            frame.lineno
            for frame in traceback.extract_tb(error.__traceback__)
            if frame.filename == SCRIPT_NAME
        ]
        line = lines[-1] if lines else None
    if not line:
        return message
    script_lines = script.splitlines()
    source = script_lines[line - 1].strip() if line <= len(script_lines) else ""
    return f"Line {line}: {message}" + (f"\n    {source}" if source else "")


def run(request: dict) -> dict:
    script = request["script"]
    namespace = {}
    # Before the scripts, so that the colors that they choose are used
    matplotlib.rcParams.update(get_style(request["theme"]))
    if request["submodel"]:
        # Only imported when it is needed, as it is slow
        from pysyslink_toolkit.submodels.SubmodelContext import SubmodelContext, get_submodel_variables
        context = SubmodelContext(**request["submodel"]["context"])
        namespace.update(get_submodel_variables(request["submodel"]["path"], context, use_block_values=True))
        plt.close("all")
    elif request["initialization_script"]:
        namespace.update(runpy.run_path(request["initialization_script"], init_globals={}))
        plt.close("all")
    namespace.update(
        __name__="__main__",
        plt=plt,
        np=np,
        plot_theme=request["theme"],
        signals=[
            SimpleNamespace(
                label=signal["label"],
                time=np.asarray(signal["time"], dtype=float),
                values=np.asarray(signal["values"]),
            )
            for signal in request["signals"]
        ],
    )
    # The time limit does not include loading Python and matplotlib, which can be slow
    # the first time
    timer = threading.Timer(request["timeout"], finish, [
        {"error": f"The plot script did not finish in {request['timeout']:g} seconds"}
    ])
    timer.daemon = True
    timer.start()
    try:
        exec(compile(script, SCRIPT_NAME, "exec"), namespace)
        figures = [plt.figure(number) for number in plt.get_fignums()]
        if not figures:
            return {"error": "The plot script did not draw anything"}
        return {"html": "\n".join(figure_to_html(figure, request["format"]) for figure in figures)}
    except BaseException as error:  # also SystemExit
        return {"error": describe_error(error, script)}
    finally:
        timer.cancel()


def decode_complex(value: dict):
    return complex(value["real"], value["imag"]) if set(value) == {"real", "imag"} else value


def finish(result: dict) -> None:
    # Written with another name first, so that the result is never read half written
    path = sys.argv[1]
    with open(path + ".tmp", "w", encoding="utf-8") as file:
        json.dump(result, file)
    os.replace(path + ".tmp", path)
    sys.stdout.flush()
    os._exit(0)  # does not wait for threads of the script


if __name__ == "__main__":
    warnings.filterwarnings("ignore", message=".*non-interactive.*")  # plt.show()
    sys.path[0] = os.getcwd()  # the folder of the model, instead of the one of this file
    finish(run(json.load(sys.stdin, object_hook=decode_complex)))
