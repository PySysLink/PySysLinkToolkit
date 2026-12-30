"""What the editor asks for while the file of a submodel is open"""
import json

import pytest

from pysyslink_toolkit import BlockHtmlError, SubmodelContext, api
from systems import create_block, create_submodel_block, create_subsystem, create_system, write_submodel, write_system

MASK = "configurationValues: [{name: k, type: double, defaultValue: 2}, {name: n, type: int, defaultValue: 1}]"


@pytest.fixture
def model(tmp_path):
    """A model with outer.spslk inside of a subsystem, that has library/inner.spslk"""
    (tmp_path / "library").mkdir()
    write_submodel(tmp_path / "library" / "inner.spslk", [], [], MASK, "total = k * factor + offset")
    write_submodel(
        tmp_path / "outer.spslk", [create_submodel_block("inner", "library/inner.spslk", 0, 0, k=("double", "gain + 1"), n=("int", 2))], [],
        "configurationValues: [{name: gain, type: double, defaultValue: 100}]", "offset = 0.5",
    )
    subsystem = create_subsystem("sub", 0, 0, [create_submodel_block("outer", "outer.spslk", 0, 0, gain=("double", 3))], [])
    return write_system(tmp_path, create_system([], [], [subsystem]), "factor = 10\noffset = 0")


def inputs(model, path, value, context=None):
    scope = create_block("scope", "scope_library", "scope", 0, 0, InputPortNumber=("int", value))
    return api.get_block_render_information(str(model.parent / "toolkit_config.yaml"), scope, str(path), context).input_ports


def test_variables_of_the_context(model):
    config = str(model.parent / "toolkit_config.yaml")
    path = model.parent / "library" / "inner.spslk"

    def value(expression, context=None):
        return float(api.get_block_html(config, create_block("a", "dummy_library", "dummy", 0, 0, Value=("double", expression)), str(path), context=context)[3:-4])

    context = SubmodelContext(str(model), ["sub", "outer", "inner"])
    assert value("total", context) == (3 + 1) * 10 + 0.5
    # The blocks are drawn with the default values, and the rest of the variables of the place where it is used
    assert inputs(model, path, "n", context) == 1
    assert inputs(model, path, "int(total + 0.5)", context) == 2 * 10 + 1
    # The model without the place
    assert value("k * factor", SubmodelContext(str(model))) == 20
    # A block that is not in the saved model
    assert value("k * factor", SubmodelContext(str(model), ["other"])) == 20
    # From another submodel, that has its default values
    assert value("k * offset", SubmodelContext(str(model.parent / "outer.spslk"), ["inner"], initialization_script="")) == 101 * 0.5
    with pytest.raises(ValueError, match="'factor' is not defined"):
        value("k")


def test_mask_that_is_not_saved(model):
    path = model.parent / "library" / "inner.spslk"
    context = SubmodelContext(mask="configurationValues: [{name: other, type: int, defaultValue: 4}]", initialization_script="more = other + 1")
    assert inputs(model, path, "more", context) == 5
    assert inputs(model, path, "3", SubmodelContext(mask="", initialization_script="")) == 3


def test_mask_html(model):
    path = str(model.parent / "library" / "inner.spslk")
    script = "import math\ntotal = k * factor\nk = [1] * 1000\ndef f(): pass\n_hidden = 1\nname = '<b>'"
    result = api.get_mask_html(path, SubmodelContext(str(model), [], MASK, script))
    parameters, variables = result.split("Variables of the initialization script")
    assert "<code>k</code></td><td><code>2</code>" in parameters and "<code>n</code>" in parameters
    assert "<code>total</code></td><td><code>20</code>" in variables and "<code>k</code>" in variables
    assert "&lt;b&gt;" in variables and "..." in variables
    assert not any(f"<code>{name}</code>" in result for name in ("math", "f", "_hidden", "factor"))
    assert "does not have parameters" in api.get_mask_html(path, SubmodelContext(mask="", initialization_script=""))
    with pytest.raises(BlockHtmlError, match="line 1 of the initialization script"):
        api.get_mask_html(path, SubmodelContext(initialization_script="total = missing"))


def test_submodel_path(model):
    def get(path, value):
        return api.get_submodel_path(create_submodel_block("s", value, 0, 0), str(path))

    assert get(model, "library/${'inner'}.spslk") == str(model.parent / "library" / "inner.spslk")
    assert get(model.parent / "outer.spslk", "new.spslk") == str(model.parent / "new.spslk")
    assert get(model, "") is None


def test_errors_of_a_submodel_block_are_shown_in_its_window(model):
    config = str(model.parent / "toolkit_config.yaml")
    path = "library/inner.spslk"
    (model.parent / "init_script.py").write_text("factor = 1\noffset = 2")
    assert api.get_block_html(config, create_submodel_block("s", path, 0, 0), str(model)).startswith("No HTML for block")
    assert api.get_block_html(config, create_submodel_block("s", "", 0, 0), str(model)).startswith("No HTML for block")
    for block, message in (
        (create_submodel_block("s", path, 0, 0, k=("double", "typo")), "Error evaluating parameter 'k'.*'typo' is not defined"),
        (create_submodel_block("s", "missing.spslk", 0, 0), "does not exist"),
    ):
        with pytest.raises(BlockHtmlError, match=message):
            api.get_block_html(config, block, str(model))


def test_scope_of_a_submodel(model):
    """It shows the results of the block of the context, and its script has the variables of that block"""
    (model.parent / "options.yaml").write_text("OutputJsonFile: output.json\n")
    (model.parent / "output.json").write_text(json.dumps({"Displays": {
        "BasicCppBlock/sub_outer_inner_deep_scope": {"times": [0, 1, 2], "values": [3, 4, 5]}
    }}))
    path = model.parent / "library" / "inner.spslk"
    scope = create_block(
        "scope", "scope_library", "scope", 1, 0, InputPortNumber=("int", 1), PlotFormat=("enum", "static"), CustomPlot=("bool", True),
        PlotScript=("code", "assert total == 40.5\nplt.plot(signals[0].time, signals[0].values)"),
    )
    config = str(model.parent / "toolkit_config.yaml")

    def get(context):
        return api.get_block_html(config, scope, str(path), ["deep"], context)

    assert 'clip-path="url' in get(SubmodelContext(str(model), ["sub", "outer", "inner"]))
    mask = SubmodelContext(mask="", initialization_script="")
    assert "Choose where the submodel is used" in get(mask)

    results = str(model.parent / "output.json")
    assert api.get_results_path(str(model)) == results
    assert api.get_results_path(str(path), SubmodelContext(str(model), ["sub", "outer", "inner"])) == results
    assert api.get_results_path(str(path), mask) is None


def test_paths_are_relative_to_the_submodel(model):
    path = model.parent / "library" / "inner.spslk"
    config = str(model.parent / "toolkit_config.yaml")
    nested = create_submodel_block("s", "other.spslk", 0, 0)
    write_submodel(path.parent / "other.spslk", [], [], "blockText: Found")
    context = SubmodelContext(str(model), ["sub", "outer", "inner"])
    assert api.get_block_render_information(config, nested, str(path), context).text == "Found"
