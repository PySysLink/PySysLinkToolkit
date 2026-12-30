import json
import os
import re
import subprocess
import sys

import pytest
import yaml

from pysyslink_toolkit import api
from pysyslink_toolkit.BlockHtmlError import BlockHtmlError
from systems import create_block, create_link, create_subsystem, create_system, write_system


def dummy(block_id, **properties):
    return create_block(block_id, "dummy_library", "dummy", 2, 3, **properties)


def compile_system(pslk_path):
    output_path = pslk_path.parent / "low_level_system.yaml"
    result = api.compile_system(str(pslk_path.parent / "toolkit_config.yaml"), str(pslk_path), str(output_path))
    assert result == "success"
    return yaml.safe_load(output_path.read_text())


def get_links(system):
    return {
        (link["SourceBlockId[string]"], link["SourcePortIdx[int]"], link["DestinationBlockId[string]"], link["DestinationPortIdx[int]"])
        for link in system["Links"]
    }


def test_compile_system(tmp_path):
    system = compile_system(write_system(tmp_path, create_system([dummy("a", Value=("double", 2.5))], [])))
    assert system == {
        "Blocks": [{
            "Id[string]": "a", "Name[string]": "a", "BlockType[string]": "DummyType", "BlockClass[string]": "DummyClass",
            "InputPortNumber[int]": 2, "InputPortTypes[vector<string>]": ["FullySupportedSignalValue.double"] * 2,
            "OutputPortNumber[int]": 3, "OutputPortTypes[vector<string>]": ["FullySupportedSignalValue.double"] * 3,
            "Value[double]": 2.5,
        }],
        "Links": [],
    }


def test_expressions_use_the_initialization_script(tmp_path):
    blocks = [dummy("a", Value=("double", "max(4, 5) - K / 3")), dummy("b")]
    system = compile_system(write_system(tmp_path, create_system(blocks, []), "K = 6"))
    assert [block["Value[double]"] for block in system["Blocks"]] == [3, 1]


def test_links_with_several_targets(tmp_path):
    links = [create_link("a", 2, ("b", 0), ("b", 1), ("a", 0)), create_link("b", 0, ("a", 1))]
    system = compile_system(write_system(tmp_path, create_system([dummy("a"), dummy("b")], links)))
    assert get_links(system) == {("a", 2, "b", 0), ("a", 2, "b", 1), ("a", 2, "a", 0), ("b", 0, "a", 1)}
    assert len({link["Id[string]"] for link in system["Links"]}) == 4


def test_block_that_is_compiled_to_several_blocks(tmp_path):
    neuron = create_block("neuron", "neuron_library", "neuron", 2, 1, Gains=("float[]", [2, "-K"]), Offset=("float", 0.5))
    links = [create_link("a", 0, ("neuron", 0)), create_link("a", 1, ("neuron", 1)), create_link("neuron", 0, ("a", 0))]
    system = compile_system(write_system(tmp_path, create_system([dummy("a"), neuron], links), "K = 3"))
    blocks = {block["Id[string]"]: block for block in system["Blocks"]}
    assert set(blocks) == {"a", "neuron_gain0", "neuron_gain1", "neuron_offset", "neuron_adder"}
    assert blocks["neuron_gain1"]["Gain[double]"] == -3.0
    assert get_links(system) == {
        ("a", 0, "neuron_gain0", 0), ("a", 1, "neuron_gain1", 0), ("neuron_gain0", 0, "neuron_adder", 0),
        ("neuron_gain1", 0, "neuron_adder", 1), ("neuron_offset", 0, "neuron_adder", 2), ("neuron_adder", 0, "a", 0),
    }


def test_nested_subsystems(tmp_path):
    def create_port(block_type, index):
        is_input = block_type == "input_port"
        return create_block(
            f"{block_type}{index}", "subsystems_library", block_type, int(not is_input), int(is_input), PortIndex=("int", index)
        )

    def create_level(blocks, links, subsystems=()):
        ports = [create_port("input_port", 0), create_port("output_port", 0)]
        subsystem = create_subsystem("sub", 1, 1, [*ports, *blocks], links)
        subsystem["jsonData"]["subsystems"] = list(subsystems)
        return subsystem

    inner = create_level(
        [dummy("a")], [create_link("input_port0", 0, ("a", 0), ("a", 1)), create_link("a", 0, ("output_port0", 0))]
    )
    outer = create_level([], [create_link("input_port0", 0, ("sub", 0)), create_link("sub", 0, ("output_port0", 0))], [inner])
    links = [create_link("a", 1, ("sub", 0)), create_link("sub", 0, ("a", 0), ("a", 1))]
    system = compile_system(write_system(tmp_path, create_system([dummy("a")], links, [outer])))
    assert [block["Id[string]"] for block in system["Blocks"]] == ["a", "sub_sub_a"]
    assert get_links(system) == {
        ("a", 1, "sub_sub_a", 0), ("a", 1, "sub_sub_a", 1), ("sub_sub_a", 0, "a", 0), ("sub_sub_a", 0, "a", 1)
    }


def get_compilation_error(directory, blocks, links):
    path = write_system(directory, create_system(blocks, links))
    result = api.compile_system(str(directory / "toolkit_config.yaml"), str(path), str(directory / "output.yaml"))
    assert result.startswith("failure")
    return result.strip().splitlines()[-1]


@pytest.mark.parametrize("block, message", [
    (create_block("a", "missing_library", "dummy", 0, 0), "No plugin could compile block 'My block' (dummy, id a)"),
    (dummy("a", Value=("double", "missing + 1")), "Error in block 'My block' (dummy, id a): Error evaluating property 'Value'"),
    ({**dummy("a"), "properties": []}, "Error in block 'My block' (dummy, id a): `properties` must be a dictionary"),
    (create_block("a", "neuron_library", "neuron", 1, 1, Gains=("float[]", [1]), Offset=("string", "text")), "Error compiling block 'My block' (neuron, id a): "),
])
def test_compilation_errors(tmp_path, block, message):
    result = get_compilation_error(tmp_path, [{**block, "label": "My block"}], [])
    assert message in result


def with_port_type(block, signal_type):
    port_type = {"port_category": "Inherited"} if signal_type is None else {
        "port_category": "FullySupportedSignalValue", "signal_value_type": signal_type}
    return {
        **block, "label": f"My {block['id']}",
        "inputPortTypes": [port_type] * block["inputPorts"], "outputPortTypes": [port_type] * block["outputPorts"],
    }


@pytest.mark.parametrize("types, links, message", [
    ((None, "double"), [], "The input port 0 of block 'My a' (dummy, id a) has nothing connected, so its type is not known"),
    # The outputs of b are not known either, but because of the input of a
    ((None, None), [create_link("a", 0, ("b", 0), ("b", 1))], "The input port 0 of block 'My a' (dummy, id a) has nothing connected"),
    ((None, None), [create_link("a", 0, ("a", 0), ("a", 1), ("b", 0), ("b", 1))], "The type of the input port 0 of block 'My a' (dummy, id a) is not known"),
    (("int", "double"), [create_link("a", 2, ("b", 1))],
     "Incompatible port types: FullySupportedSignalValue.int and FullySupportedSignalValue.double. "
     "In the link from the output port 2 of block 'My a' (dummy, id a) to the input port 1 of block 'My b' (dummy, id b)"),
    (("double", "double"), [create_link("a", 5, ("b", 1))], "Invalid source port 5 on block 'My a' (dummy, id a)"),
    (("double", "double"), [create_link("a", 0, ("b", 7))], "Invalid target port 7 on block 'My b' (dummy, id b)"),
])
def test_errors_in_the_ports(tmp_path, types, links, message):
    blocks = [with_port_type(dummy(block_id), signal_type) for block_id, signal_type in zip("ab", types)]
    assert message in get_compilation_error(tmp_path, blocks, links)


def test_block_libraries(tmp_path):
    write_system(tmp_path, create_system([], []))
    config_path = str(tmp_path / "toolkit_config.yaml")
    names = {library.name for library in api.get_available_block_libraries(config_path)}
    assert {"dummy_library", "neuron_library", "subsystems_library"} <= names

    libraries = api.get_available_block_libraries_with_previews(config_path)
    library = next(library for library in libraries if library["name"] == "dummy_library")
    preview = library["blockTypes"][0]["previewRenderInformation"]
    assert preview["shape"] == "square"
    assert (preview["default_width"], preview["default_height"]) == (140.0, 60.0)
    assert (preview["input_ports"], preview["output_ports"]) == (2, 3)


def test_block_render_information(tmp_path):
    path = write_system(tmp_path, create_system([], []), "K = 2")
    block = create_block("neuron", "neuron_library", "neuron", 0, 0, Gains=("float[]", [1, "K", 3]))
    render = api.get_block_render_information(str(tmp_path / "toolkit_config.yaml"), block, str(path))
    assert (render.input_ports, render.output_ports) == (3, 1)
    assert render.text == "neuron"
    assert set(render.additional_properties) == {"Offset"}  # The block does not have it
    assert json.loads(render.to_json())["input_port_types"][2]["signal_value_type"] == "double"


def test_block_html(tmp_path):
    path = write_system(tmp_path, create_system([], []))
    config_path = str(tmp_path / "toolkit_config.yaml")
    assert api.get_block_html(config_path, dummy("a", Value=("double", "1 + 1")), str(path)) == "<p>2</p>"
    with pytest.raises(BlockHtmlError, match="Error evaluating property 'Value'"):
        api.get_block_html(config_path, dummy("a", Value=("double", "missing")), str(path))


def run_cli(tmp_path, command, simulator, *arguments, file="system.pslk"):
    """Runs the command line interface with a script instead of the simulator"""
    path = tmp_path / "bin" / "PySysLinkBase"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"#!/bin/sh\n{simulator}\n")
    path.chmod(0o755)
    return subprocess.run(
        [sys.executable, "-m", "pysyslink_toolkit.cli", command, *arguments, file], cwd=tmp_path, capture_output=True, text=True,
        env={**os.environ, "PATH": f"{path.parent}{os.pathsep}{os.environ['PATH']}"},
    )


def test_command_line(tmp_path):
    write_system(tmp_path, create_system([dummy("a")], []))
    assert run_cli(tmp_path, "compile", "exit 1").returncode == 0
    low_level_path = tmp_path / "system_low_level_system.yaml"
    assert yaml.safe_load(low_level_path.read_text())["Links"] == []

    result = run_cli(tmp_path, "run", 'echo "$@"')
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.split()[:-1] == ["--log-level", "warning", str(low_level_path)]
    assert not (tmp_path / "stdout.txt").exists()


@pytest.mark.parametrize("arguments, engine_arguments, topics", [
    (["--log-level", "error"], ["--log-level", "error"], set()),
    (["--verbose", "compile"], [], {"compile"}),
    (["--verbose", "toolkit/libraries,solver,plugin/cpp"], ["--verbose", "solver,plugin/cpp"], {"libraries"}),
    (["--verbose", "engine"], ["--verbose", "engine"], set()),
    (["--extra-verbose"], ["--extra-verbose"], {"config", "libraries", "compile", "run"})])
def test_log_arguments(tmp_path, arguments, engine_arguments, topics):
    write_system(tmp_path, create_system([dummy("a")], []))
    result = run_cli(tmp_path, "run", 'echo "$@"', *arguments)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split()[:-2] == engine_arguments
    assert set(re.findall(r"^\d\d:\d\d:\d\d\.\d{3} DEBUG \[toolkit/([\w-]+)\] ", result.stderr, re.MULTILINE)) == topics


def test_wrong_log_arguments(tmp_path):
    write_system(tmp_path, create_system([dummy("a")], []))
    assert run_cli(tmp_path, "run", "exit 0", "--verbose").returncode != 0
    assert run_cli(tmp_path, "run", "exit 0", "--extra-verbose", "--verbose", "ports").returncode != 0


def test_submodels_can_not_be_simulated(tmp_path):
    path = write_system(tmp_path, create_system([], []))
    path.rename(tmp_path / "system.spslk")
    result = run_cli(tmp_path, "run", "exit 0", file="system.spslk")
    assert result.returncode == 1
    assert "'system.spslk' is a submodel, that can only be simulated as part of a model" in result.stderr
    assert "only be simulated as part" in api.compile_system(None, str(tmp_path / "system.spslk"), str(tmp_path / "output.yaml"))


def test_silent(tmp_path):
    write_system(tmp_path, create_system([dummy("a", Value=("double", "missing"))], []))
    for command in ("compile", "run"):
        result = run_cli(tmp_path, command, "exit 0", "--log-level", "silent")
        assert (result.returncode, result.stdout, result.stderr) == (1, "", "")


def test_command_line_errors(tmp_path):
    write_system(tmp_path, create_system([dummy("a")], []))
    result = run_cli(tmp_path, "run", "echo 'the simulation failed' >&2; exit 1")
    assert result.returncode != 0
    assert "the simulation failed" in result.stderr
    assert "ERROR [toolkit/run] The simulation failed, PySysLinkBase ended with exit code 1" in result.stderr

    write_system(tmp_path, create_system([dummy("a", Value=("double", "missing"))], []))
    for command in ("compile", "run"):
        result = run_cli(tmp_path, command, "exit 0")
        assert result.returncode != 0
        assert result.stderr.count("ERROR") == 1 and "missing" in result.stderr


def test_export_blocks(tmp_path):
    write_system(tmp_path, create_system([], []))
    plugin = tmp_path / "plugins" / "described_plugin"
    plugin.mkdir(parents=True)
    (plugin / "described.pslkblp.yaml").write_text("""
pluginName: described
pluginType: coreBlockLibrary
blockType: Described
blockLibraries:
  - name: described
    blockTypes:
      - name: Sum
        description: Adds its inputs
        metadata: {category: Math}
        configurationValues:
          - {name: Gains, defaultValue: [1, 1], type: "double[]", description: One for each input}
        inputPortNumber: length(Gains)
        outputPortNumber: 1
        inputPortTypes:
          all: {signal_value_type: double}
""")
    (tmp_path / "blocks_config.yaml").write_text("plugin_paths: [./plugins]\nblock_palette_path: ./palette.yaml\n")
    (tmp_path / "palette.yaml").write_text("categories:\n  - {name: Math, blocks: [core_described/Sum]}\nhidden: [scope_library/scope]\n")

    result = run_cli(tmp_path, "export-blocks", "exit 1", "--toolkit-config", "blocks_config.yaml", file="blocks.json")
    assert result.returncode == 0, result.stderr
    catalog = json.loads((tmp_path / "blocks.json").read_text())
    assert result.stdout == f"{len(catalog['blocks'])} blocks written to blocks.json\n"
    assert catalog["categories"][0] == {"name": "Math", "blocks": ["core_described/Sum"], "subcategories": []}
    assert catalog["hidden"] == ["scope_library/scope"]
    assert catalog["blocks"]["core_described/Sum"] == {
        "description": "Adds its inputs",
        "properties": [{"name": "Gains", "type": "double[]", "defaultValue": [1, 1], "description": "One for each input"}],
        "inputs": {
            "number": "length(Gains)",
            "types": {"all": {"port_category": "FullySupportedSignalValue", "signal_value_type": "double", "inheritance_group": 0}},
        },
        "outputs": {"number": 1},
    }


def test_all_the_blocks_of_the_toolkit_are_described(tmp_path):
    (tmp_path / "toolkit_config.yaml").write_text("plugin_paths: [./plugins]\n")
    api.export_block_catalog(str(tmp_path / "toolkit_config.yaml"), str(tmp_path / "blocks.json"))
    blocks = json.loads((tmp_path / "blocks.json").read_text())["blocks"]
    system_libraries = ("scope_library", "subsystems_library", "routing_library", "annotations_library")
    descriptions = {name: block["description"] for name, block in blocks.items() if name.split("/")[0] in system_libraries}
    assert len(descriptions) == 8
    assert all(descriptions.values()), descriptions
