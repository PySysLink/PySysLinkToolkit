import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from matplotlib.figure import Figure
import yaml
import pysyslink_toolkit
from pysyslink_toolkit.BlockHtmlError import BlockHtmlError
from pysyslink_toolkit.BlockRenderInformation import BlockRenderInformation
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlock, LowLevelBlockStructure
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock

from pysyslink_toolkit.block_libraries.system.scope_plugin.plot_html import figure_to_html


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

    def _get_block_render_information(self, high_level_block: HighLevelBlock, pslk_path: str) -> BlockRenderInformation:
        render_information = super()._get_block_render_information(high_level_block, pslk_path)
        # Scopes created before these properties existed get them from here
        block_type_config = self.get_block_type_config(high_level_block.block_library, high_level_block.block_type)
        render_information.additional_properties = {
            name: value
            for name, value in block_type_config.configurationValues.items()
            if name not in high_level_block.properties
        }
        return render_information

    def _get_block_html(self, high_level_block, pslk_path):
        with open(pslk_path, "r") as f:
            system_json = json.load(f)

        output_filename = self._get_output_filename(system_json, pslk_path)
        if not os.path.exists(output_filename):
            return f"Simulation output file '{output_filename}' not found."

        with open(output_filename, "r") as f:
            displays = json.load(f).get("Displays", {})

        signals = []
        for input_port_idx in range(high_level_block.input_ports):
            display = displays.get("BasicCppBlock/" + self._get_display_id(high_level_block, input_port_idx), {})
            signals.append({
                "label": f"Input {input_port_idx + 1}",
                "time": display.get("times", []),
                "values": display.get("values", []),
            })

        plot_format = self._get_property_value(high_level_block, "PlotFormat", "interactive")
        if self._get_property_value(high_level_block, "CustomPlot", False):
            if not any(signal["time"] for signal in signals):
                return "There is no data for this scope. Run the simulation to see the plot."
            script = self._get_property_value(high_level_block, "PlotScript", "")
            return self._run_script(script, signals, plot_format, system_json, pslk_path)
        return self._default_plot(signals, plot_format)

    @staticmethod
    def _default_plot(signals, plot_format):
        # Without pyplot, which would keep every figure in memory
        axes = Figure().add_subplot()
        for signal in signals:
            if signal["time"]:
                axes.plot(signal["time"], signal["values"], label=signal["label"])
        if len(signals) > 1:
            axes.legend()
        return figure_to_html(axes.figure, plot_format)

    def _run_script(self, script, signals, plot_format, system_json, pslk_path):
        # In another process, so that an endless loop does not block the server
        model_directory = os.path.dirname(os.path.abspath(pslk_path))
        initialization_script = system_json.get("initialization_python_script_path")
        request = {
            "script": script,
            "signals": signals,
            "format": plot_format,
            "initialization_script":
                os.path.join(model_directory, initialization_script) if initialization_script else None,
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
            print(f"Output of the plot script: {process.stdout}")
        if "error" in result:
            raise BlockHtmlError(result["error"])
        return result["html"]

    @staticmethod
    def _get_output_filename(system_json, pslk_path):
        # Relative paths, also the one of the output, are relative to the folder of the model
        model_directory = os.path.dirname(os.path.abspath(pslk_path))
        with open(os.path.join(model_directory, system_json["simulation_configuration"]), "r") as f:
            sim_config = yaml.safe_load(f)
        output_filename = sim_config.get("OutputJsonFile") or "simulation_output.json"
        return os.path.normpath(os.path.join(model_directory, output_filename))

    @staticmethod
    def _get_display_id(high_level_block, input_port_idx):
        return high_level_block.id if input_port_idx == 0 else f"{high_level_block.id}_{input_port_idx}"

    @staticmethod
    def _get_property_value(high_level_block, name, default):
        return high_level_block.properties.get(name, {}).get("value", default)
