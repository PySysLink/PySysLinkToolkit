"""
Information for the editor while the file of a submodel is open, that depends on where the submodel is used.
"""
import html
import json
import os
from dataclasses import dataclass
from typing import Any, Dict, Sequence, Tuple

from pysyslink_toolkit.HighLevelSystem import load_parameter_environment
from pysyslink_toolkit.logs import get_logger
from pysyslink_toolkit.submodels.Submodel import (
    Submodel, is_submodel_block, is_submodel_file, load_submodel, load_submodel_of_block
)

log = get_logger("render")

_MAXIMUM_VALUE_LENGTH = 200


@dataclass(frozen=True)
class SubmodelContext:
    # Model where the submodel is used, or None if it is not known
    pslk_path: str | None = None
    # The subsystems and submodels to get to the block with the submodel, that is the last one. Empty if it is not known.
    block_ids: Sequence[str] = ()
    # To use instead of the ones of the file, if they are not saved yet
    mask: str | None = None
    initialization_script: str | None = None


def load_model_variables(pslk_path: str) -> Dict[str, Any]:
    """Variables for the blocks of a model, or of a submodel whose parameters have the default values"""
    if is_submodel_file(pslk_path):
        return get_submodel_variables(pslk_path, SubmodelContext())
    with open(pslk_path, encoding="utf-8") as f:
        text = f.read()
    system = json.loads(text) if text.strip() else {}
    return load_parameter_environment(pslk_path, system.get("initialization_python_script_path"))


def _find_block(context: SubmodelContext) -> Tuple[Dict[str, Any] | None, Dict[str, Any], str]:
    """
    The block with the submodel, the variables that it can use, and the folder of the file where it is.

    If the block is not in the saved model, it is None, and the variables are the ones of the last system that was found.
    """
    variables = load_model_variables(context.pslk_path)
    directory = os.path.dirname(os.path.abspath(context.pslk_path))
    with open(context.pslk_path, encoding="utf-8") as f:
        text = f.read()
    system = json.loads(text) if text.strip() else {}
    submodel_block = None

    for block_id in context.block_ids:
        if submodel_block is not None:
            submodel = load_submodel_of_block(submodel_block, variables, directory)
            if submodel is None:
                break
            parameters = submodel.get_parameters(submodel_block.get("properties", {}), variables, directory)
            variables = submodel.get_variables(parameters, variables)
            system, directory, submodel_block = submodel.system, submodel.directory, None

        subsystem = next((s for s in system.get("subsystems") or [] if s["id"] == block_id), None)
        if subsystem is not None:
            system = subsystem["jsonData"]
            continue
        submodel_block = next((b for b in system.get("blocks") or [] if b["id"] == block_id and is_submodel_block(b)), None)
        if submodel_block is None:
            log.debug("The block %s is not in %s", context.block_ids, context.pslk_path)
            break
    return submodel_block, variables, directory


def _load_edited_submodel(
    path: str, context: SubmodelContext, use_block_values: bool
) -> Tuple[Submodel, Dict[str, Any], Dict[str, Any]]:
    """The submodel, its parameters, and the variables of the system where it is"""
    submodel = load_submodel(path, context.mask, context.initialization_script)
    block, variables, directory = None, {}, submodel.directory
    if context.pslk_path is not None:
        block, variables, directory = _find_block(context)
    properties = block.get("properties", {}) if block and use_block_values else {}
    return submodel, submodel.get_parameters(properties, variables, directory), variables


def get_submodel_variables(path: str, context: SubmodelContext, use_block_values: bool = False) -> Dict[str, Any]:
    """
    Variables for the blocks of a submodel. The parameters have the values of the block of the context, or the default ones.
    """
    submodel, parameters, variables = _load_edited_submodel(path, context, use_block_values)
    return submodel.get_variables(parameters, variables)


def get_mask_html(path: str, context: SubmodelContext) -> str:
    """The variables that a submodel adds to the ones of the model, with the default values of the parameters"""
    submodel, parameters, variables = _load_edited_submodel(path, context, use_block_values=False)
    script_variables = {
        name: value for name, value in submodel.run_initialization_script(parameters, variables)[1].items()
        if not name.startswith("_") and not callable(value) and type(value).__name__ != "module"
    }

    def write_table(title: str, values: Dict[str, Any]) -> str:
        rows = []
        for name, value in values.items():
            text = repr(value)
            text = text if len(text) <= _MAXIMUM_VALUE_LENGTH else text[:_MAXIMUM_VALUE_LENGTH] + "..."
            rows.append(f"<tr><td><code>{html.escape(name)}</code></td><td><code>{html.escape(text)}</code></td></tr>")
        return f"<h4>{title}</h4><table>{''.join(rows)}</table>" if rows else ""

    return (
        write_table("Parameters, with their default values", parameters)
        + write_table("Variables of the initialization script", script_variables)
    ) or "<p>The submodel does not have parameters.</p>"
