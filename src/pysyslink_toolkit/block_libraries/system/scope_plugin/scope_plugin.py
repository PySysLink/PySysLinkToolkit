import dataclasses
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.mathtext import MathTextParser
import pysyslink_toolkit
from pysyslink_toolkit.BlockHtmlError import BlockHtmlError
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlock, LowLevelBlockStructure
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock

from pysyslink_toolkit.block_libraries.system.scope_plugin.plot_html import figure_to_html
from pysyslink_toolkit.block_libraries.system.scope_plugin.plot_style import get_plot_theme, plot_style
from pysyslink_toolkit.ConfigurationFiles import INITIALIZATION_SCRIPT, SIMULATION_OPTIONS, get_configuration_file
from pysyslink_toolkit.logs import get_logger
from pysyslink_toolkit.simulation_options.SimulationOptions import get_output_path, load_simulation_options
from pysyslink_toolkit.submodels.Submodel import is_submodel_file

log = get_logger("render")


class ScopePlugin(pysyslink_toolkit.BlockLibraryPlugin):   
    _SCRIPT_TIMEOUT = 5.0
    # Includes starting Python and the initialization script
    _PROCESS_TIMEOUT = 25.0

    def _compile_block(self, high_level_block: HighLevelBlock, pslk_path: str) -> LowLevelBlockStructure:
        port_map = {}
        blocks = []

        for input_port_idx, input_port_type in enumerate(high_level_block.input_port_types):
            display_id = self._get_display_id(high_level_block, input_port_idx)
            block = LowLevelBlock(
                id=display_id,
                name=f"Scope {high_level_block.label} Display {input_port_idx + 1}",
                block_type="BasicCpp",
                block_class="BasicBlocks/Display",
                input_port_number=1,
                input_port_types=[input_port_type.to_string()],
                output_port_number=0,
                output_port_types=[],
            )
            blocks.append(block)
            port_map[("input", input_port_idx)] = (display_id, 0)

        return LowLevelBlockStructure(blocks, [], port_map)

    def _get_block_html(self, high_level_block, pslk_path):
        if is_submodel_file(pslk_path):
            return "The results are the ones of a model. Choose where the submodel is used, in its context, to see them."
        with open(pslk_path, "r") as f:
            system_json = json.load(f)

        output_filename = self._get_output_filename(system_json, pslk_path)
        if not os.path.exists(output_filename):
            return f"Simulation output file '{output_filename}' not found."

        with open(output_filename, "r") as f:
            displays = json.load(f).get("Displays", {})

        signals = []
        for input_port_idx, name in enumerate(high_level_block.input_signal_names):
            display = displays.get("BasicCppBlock/" + self._get_display_id(high_level_block, input_port_idx), {})
            signals.append({
                "label": self._get_label(name.text) if name else f"Input {input_port_idx + 1}",
                "time": display.get("times", []),
                "values": display.get("values", []),
            })

        plot_format = self._get_property_value(high_level_block, "PlotFormat", "interactive")
        plot_theme = get_plot_theme(self._get_property_value(high_level_block, "PlotTheme", "auto"), high_level_block.theme)
        if self._get_property_value(high_level_block, "CustomPlot", False):
            if not any(signal["time"] for signal in signals):
                return "There is no data for this scope. Run the simulation to see the plot."
            script = self._get_property_value(high_level_block, "PlotScript", "")
            return self._run_script(script, signals, plot_format, plot_theme, system_json, pslk_path, high_level_block.edited_submodel)
        # The name of the block of the only signal does not say anything new
        has_legend = len(signals) > 1 or any(name and name.is_from_link for name in high_level_block.input_signal_names)
        with plot_style(plot_theme):
            return self._default_plot(signals, plot_format, has_legend)

    @staticmethod
    def _get_label(name):
        # The legends do not show the names that start with _
        label = (" " if name.startswith("_") else "") + name.replace("$$", "$")
        try:
            MathTextParser("path").parse(label)
        except ValueError:
            # Matplotlib does not support all of LaTeX, and would not draw the plot
            return label.replace("$", r"\$")
        return label

    @staticmethod
    def _default_plot(signals, plot_format, has_legend):
        # Without pyplot, which would keep every figure in memory
        axes = Figure().add_subplot()
        for signal in signals:
            if signal["time"]:
                axes.plot(signal["time"], signal["values"], label=signal["label"])
        if has_legend and axes.lines:
            axes.legend()
        return figure_to_html(axes.figure, plot_format)

    def _run_script(self, script, signals, plot_format, plot_theme, system_json, pslk_path, edited_submodel):
        # In another process, so that an endless loop does not block the server
        model_directory = os.path.dirname(os.path.abspath(pslk_path))
        request = {
            "script": script,
            "signals": signals,
            "format": plot_format,
            "theme": plot_theme,
            "initialization_script": get_configuration_file(system_json, INITIALIZATION_SCRIPT, pslk_path),
            "submodel": {
                "path": edited_submodel[0], "context": dataclasses.asdict(edited_submodel[1])
            } if edited_submodel else None,
            "timeout": self._SCRIPT_TIMEOUT,
        }
        with tempfile.TemporaryDirectory() as directory:
            result_path = os.path.join(directory, "result.json")
            try:
                process = subprocess.run(
                    [sys.executable, str(Path(__file__).with_name("plot_script_runner.py")), result_path],
                    input=json.dumps(request),
                    cwd=model_directory,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self._PROCESS_TIMEOUT,
                )
            except subprocess.TimeoutExpired:
                raise BlockHtmlError("The plot took too long to draw") from None
            if not os.path.exists(result_path):
                raise BlockHtmlError(f"The process that draws the plot failed:\n{process.stdout[-2000:]}")
            with open(result_path, encoding="utf-8") as f:
                result = json.load(f)

        if process.stdout:
            log.debug("Output of the plot script: %s", process.stdout)
        if "error" in result:
            raise BlockHtmlError(result["error"])
        return result["html"]

    @staticmethod
    def _get_output_filename(system_json, pslk_path):
        options_path = get_configuration_file(system_json, SIMULATION_OPTIONS, pslk_path)
        return get_output_path(load_simulation_options(options_path, pslk_path), pslk_path)

    @staticmethod
    def _get_display_id(high_level_block, input_port_idx):
        return high_level_block.id if input_port_idx == 0 else f"{high_level_block.id}_{input_port_idx}"

    @staticmethod
    def _get_property_value(high_level_block, name, default):
        return high_level_block.properties.get(name, {}).get("value", default)
