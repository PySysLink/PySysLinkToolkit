"""Helpers to write the .pslk files of the tests."""

import json
from pathlib import Path

DOUBLE = {"port_category": "FullySupportedSignalValue", "signal_value_type": "double", "inheritance_group": 0}


def create_block(block_id, library, block_type, inputs, outputs, **properties):
    """The properties are {name: (type, value)}"""
    return {
        "id": block_id, "label": block_id, "x": 0, "y": 0, "blockLibrary": library, "blockType": block_type,
        "inputPorts": inputs, "inputPortTypes": [DOUBLE] * inputs,
        "outputPorts": outputs, "outputPortTypes": [DOUBLE] * outputs,
        "properties": {name: {"type": value[0], "value": value[1]} for name, value in properties.items()},
    }


def create_link(source, source_port, *targets):
    """A link from a port to one or more (block, port), like the ones of the editor"""
    link_id = f"{source}_{source_port}"
    segments = [f"{link_id}_segment{i}" for i in range(len(targets))]
    return {
        "id": link_id, "sourceId": source, "sourcePort": source_port, "sourceX": 0, "sourceY": 0,
        "targetNodes": {
            segment: {"targetId": block, "port": port, "x": 10, "y": 0}
            for segment, (block, port) in zip(segments, targets)
        },
        "segmentNode": {
            "id": f"{link_id}_root", "orientation": "Horizontal", "xOrY": 0,
            "children": [
                {"id": segment, "orientation": "Vertical", "xOrY": 0, "children": []} for segment in segments
            ],
        },
    }


def create_subsystem(subsystem_id, inputs, outputs, blocks, links):
    return {
        "id": subsystem_id, "label": subsystem_id, "x": 0, "y": 0,
        "inputPorts": inputs, "inputPortTypes": [DOUBLE] * inputs,
        "outputPorts": outputs, "outputPortTypes": [DOUBLE] * outputs,
        "jsonData": create_system(blocks, links),
    }


def create_submodel_block(block_id, path, inputs, outputs, **parameters):
    return create_block(block_id, "subsystems_library", "submodel", inputs, outputs, SubmodelPath=("file", path), **parameters)


def write_submodel(path: Path, blocks, links, mask="", initialization_script="", subsystems=()):
    submodel = {
        "version": 1, "blocks": blocks, "links": links, "subsystems": list(subsystems),
        "mask": mask, "initialization_script": initialization_script,
    }
    path.write_text(json.dumps(submodel))
    return submodel


def create_system(blocks, links, subsystems=()):
    return {
        "version": 1, "simulation_configuration": "options.yaml", "toolkit_configuration_path": "toolkit_config.yaml",
        "initialization_python_script_path": "", "blocks": blocks, "links": links, "subsystems": list(subsystems),
    }


def write_system(directory: Path, system, initialization_script=None) -> Path:
    """Writes the system and its toolkit configuration, with the plugins of the tests"""
    if initialization_script is not None:
        (directory / "init_script.py").write_text(initialization_script)
        system = {**system, "initialization_python_script_path": "init_script.py"}
    plugins = Path(__file__).resolve().parent / "plugins"
    (directory / "toolkit_config.yaml").write_text(json.dumps({"plugin_paths": [str(plugins)]}))
    (directory / "options.yaml").write_text("StartTime: 0.0\nStopTime: 1.0\n")
    path = directory / "system.pslk"
    path.write_text(json.dumps(system))
    return path
