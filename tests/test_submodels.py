import json

import pytest

from pysyslink_toolkit import api
from systems import create_block, create_link, create_submodel_block, create_subsystem, create_system, write_submodel, write_system
from test_api import compile_system, dummy, get_links

GAIN_MASK = """
configurationValues:
  - {name: k, type: double, defaultValue: 2.0, label: Gain, min: 0}
"""


def port(block_type, index, label=None):
    is_input = block_type == "input_port"
    block = create_block(
        f"{block_type}{index}", "subsystems_library", block_type, int(not is_input), int(is_input), PortIndex=("int", index)
    )
    return {**block, "label": label or block["label"]}


def write_simple_submodel(path, value="k", mask=GAIN_MASK, script="", **arguments):
    """A submodel with one input, one output, and the block "a" """
    return write_submodel(
        path, [port("input_port", 0, "u"), port("output_port", 0, "y"), dummy("a", Value=("double", value))],
        [create_link("input_port0", 0, ("a", 0), ("a", 1)), create_link("a", 0, ("output_port0", 0))], mask, script, **arguments,
    )


def compile_submodels(tmp_path, *blocks, script="", extra_blocks=()):
    """The blocks are connected to the block "source" """
    links = [create_link("source", 0, *((block["id"], 0) for block in blocks), ("source", 0), ("source", 1))]
    system = compile_system(write_system(tmp_path, create_system([dummy("source"), *blocks, *extra_blocks], links), script))
    return {block["Id[string]"]: block for block in system["Blocks"]}, get_links(system)


def get_error(tmp_path, *blocks, script=""):
    path = write_system(tmp_path, create_system([dummy("source"), *blocks], [create_link("source", 0, *((b["id"], 0) for b in blocks))]), script)
    result = api.compile_system(str(tmp_path / "toolkit_config.yaml"), str(path), str(tmp_path / "output.yaml"))
    assert result.startswith("failure")
    return result


def render(tmp_path, block, path=None, script=""):
    system_path = write_system(tmp_path, create_system([], []), script)
    return api.get_block_render_information(str(tmp_path / "toolkit_config.yaml"), block, str(path or system_path))


def test_instances_have_their_own_parameters(tmp_path):
    write_simple_submodel(tmp_path / "gain.spslk", value="total", script="total = k * factor")
    blocks, links = compile_submodels(
        tmp_path,
        create_submodel_block("s1", "gain.spslk", 1, 1, k=("double", 3)),
        create_submodel_block("s2", "gain.spslk", 1, 1, k=("double", "2*k")),  # The k of the model
        create_submodel_block("s3", "gain.spslk", 1, 1),
        extra_blocks=[dummy("outside", Value=("double", "k"))],
        script="k = 5\nfactor = 10",
    )
    assert {name: block["Value[double]"] for name, block in blocks.items()} == {
        "source": 1, "outside": 5, "s1_a": 30, "s2_a": 100, "s3_a": 20,
    }
    assert links == {
        *(("source", 0, f"{name}_a", index) for name in ("s1", "s2", "s3") for index in (0, 1)),
        ("source", 0, "source", 0), ("source", 0, "source", 1),
    }


def test_result_is_the_same_as_with_a_subsystem(tmp_path):
    submodel = write_simple_submodel(tmp_path / "gain.spslk", value=2)
    links = [create_link("source", 1, ("s", 0)), create_link("s", 0, ("source", 0), ("source", 1))]
    subsystem = create_subsystem("s", 1, 1, submodel["blocks"], submodel["links"])
    expected = compile_system(write_system(tmp_path, create_system([dummy("source")], links, [subsystem])))
    block = create_submodel_block("s", "gain.spslk", 1, 1)
    assert compile_system(write_system(tmp_path, create_system([dummy("source"), block], links))) == expected


def test_nested_submodels_and_subsystems(tmp_path):
    (tmp_path / "library" / "inner").mkdir(parents=True)
    write_simple_submodel(tmp_path / "library" / "inner" / "gain.spslk")
    ports = [port("input_port", 0), port("output_port", 0)]
    links = [create_link("input_port0", 0, ("s", 0)), create_link("s", 0, ("output_port0", 0))]
    # The path is relative to the file, also inside of a subsystem
    block = create_submodel_block("s", "inner/gain.spslk", 1, 1, k=("double", "gain + 1"))
    write_submodel(
        tmp_path / "library" / "outer.spslk", ports, links,
        "configurationValues: [{name: gain, type: double, defaultValue: 1}]",
        subsystems=[create_subsystem("s", 1, 1, [*ports, {**block, "id": "s"}], links)],
    )
    blocks, _ = compile_submodels(tmp_path, create_submodel_block("top", "library/outer.spslk", 1, 1, gain=("double", 6)))
    assert blocks["top_s_s_a"]["Value[double]"] == 7


def test_submodel_does_not_change_the_variables_of_the_others(tmp_path):
    write_simple_submodel(tmp_path / "gain.spslk", value="values[0]", script="values[0] += k\nother = 1")
    blocks, _ = compile_submodels(
        tmp_path, *(create_submodel_block(name, "gain.spslk", 1, 1) for name in ("s1", "s2")),
        extra_blocks=[dummy("outside", Value=("double", "values[0]"))], script="import numpy as np\nvalues = np.array([1.0, 2.0])",
    )
    assert [blocks[name]["Value[double]"] for name in ("s1_a", "s2_a", "outside")] == [3, 3, 1]


def test_script_can_define_functions(tmp_path):
    write_simple_submodel(
        tmp_path / "gain.spslk", value="double(k)", script="import math\ndef double(x):\n    return helper(x) * 2\ndef helper(x):\n    return math.ceil(x)")
    blocks, _ = compile_submodels(tmp_path, create_submodel_block("s", "gain.spslk", 1, 1, k=("double", 1.5)))
    assert blocks["s_a"]["Value[double]"] == 4


def test_ports_depend_on_the_parameters(tmp_path):
    """The ones saved in the file are for the default values"""
    neuron = create_block("neuron", "neuron_library", "neuron", 1, 1, Gains=("float[]", "gains"), Offset=("float", 0))
    write_submodel(
        tmp_path / "neuron.spslk", [port("input_port", 0), port("input_port", 1), port("output_port", 0), neuron],
        [create_link("input_port0", 0, ("neuron", 0)), create_link("input_port1", 0, ("neuron", 1)), create_link("neuron", 0, ("output_port0", 0))],
        "configurationValues: [{name: gains, type: 'double[]', defaultValue: [1]}]",
    )
    block = create_submodel_block("s", "neuron.spslk", 2, 1, gains=("double[]", [3, "4"]))
    links = [create_link("source", 0, ("s", 0), ("s", 1)), create_link("s", 0, ("source", 0), ("source", 1))]
    system = compile_system(write_system(tmp_path, create_system([dummy("source"), block], links)))
    assert ("source", 0, "s_neuron_gain1", 0) in get_links(system)


def test_scope_ports_and_display_ids(tmp_path):
    """The scope of an instance has the results of that instance"""
    scope = create_block("scope", "scope_library", "scope", 1, 0, InputPortNumber=("int", "n"))
    write_submodel(
        tmp_path / "scope.spslk", [port("input_port", 0), scope], [create_link("input_port0", 0, ("scope", 0), ("scope", 1))],
        "configurationValues: [{name: n, type: int, defaultValue: 1}]",
    )
    blocks, _ = compile_submodels(tmp_path, *(create_submodel_block(name, "scope.spslk", 1, 0, n=("int", 2)) for name in ("s1", "s2")))
    assert set(blocks) == {"source", "s1_scope", "s1_scope_1", "s2_scope", "s2_scope_1"}


def test_mask_types_replace_the_saved_ones(tmp_path):
    write_simple_submodel(tmp_path / "gain.spslk")
    blocks, _ = compile_submodels(tmp_path, create_submodel_block("s", "gain.spslk", 1, 1, k=("string", "1 + 1"), removed=("double", "?")))
    assert blocks["s_a"]["Value[double]"] == 2


def test_paths_are_relative_to_their_file(tmp_path):
    (tmp_path / "library").mkdir()
    mask = """
configurationValues:
  - {name: data, type: file, defaultValue: default.csv}
  - {name: files, type: 'file[]', defaultValue: ['', '~/a', /b, c]}
"""
    write_simple_submodel(tmp_path / "library" / "gain.spslk", value="len(data)", mask=mask)
    instance = create_submodel_block("s", "library/gain.spslk", 1, 1)
    parameters = render(tmp_path, instance).additional_properties
    # As they are copied to the block, that is in another folder
    assert parameters["data"].defaultValue == "library/default.csv"
    assert parameters["files"].defaultValue == ["", "~/a", "/b", "library/c"]

    def compiled_length(**properties):
        blocks, _ = compile_submodels(tmp_path, create_submodel_block("s", "library/gain.spslk", 1, 1, **properties))
        return blocks["s_a"]["Value[double]"]

    assert compiled_length() == compiled_length(data=("file", "library/default.csv")) == len(str(tmp_path / "library/default.csv"))


def test_paths_of_the_blocks_of_a_submodel(tmp_path):
    from pysyslink_toolkit.HighLevelSystem import HighLevelSystem

    (tmp_path / "library").mkdir()
    block = dummy("a", inside=("file", "data/x.csv"), given=("file", "${data}"), many=("directory[]", ["y", "${data}"]), text=("string", "x"))
    write_submodel(
        tmp_path / "library" / "files.spslk", [block], [], "configurationValues: [{name: data, type: file, defaultValue: ''}]")
    instance = create_submodel_block("s", "library/files.spslk", 0, 0, data=("file", "../${name}.csv"))
    path = write_system(tmp_path, create_system([instance], []), "name = 'z'")
    system, _ = HighLevelSystem.from_dict_file(str(path), json.loads(path.read_text()))
    properties = {name: entry["value"] for name, entry in system.subsystems[0].json_data.blocks[0].properties.items()}
    given = str(tmp_path.parent / "z.csv")
    library = tmp_path / "library"
    assert properties == {"inside": str(library / "data/x.csv"), "given": given, "many": [str(library / "y"), given], "text": "x"}


def test_render_information(tmp_path):
    mask = GAIN_MASK + "  - {name: mode, type: enum, defaultValue: fast, options: [fast, slow], visibleWhen: {k: 2}}\n"
    write_simple_submodel(tmp_path / "gain.spslk", mask=mask + "blockTextExpression: \"mode + ' ' + str(k)\"\nblockShape: triangle\nblockWidth: 90")
    information = render(tmp_path, create_submodel_block("s", "gain.spslk", 0, 0, k=("double", "v + 1")), script="v = 3").to_dict()
    assert (information["text"], information["shape"], information["default_width"]) == ("fast 4", "triangle", 90)
    assert (information["input_ports"], information["input_port_labels"]) == (1, ["u"])
    assert (information["output_ports"], information["output_port_labels"]) == (1, ["y"])
    assert [port["port_category"] for port in information["input_port_types"]] == ["Inherited"]
    assert information["additional_properties"]["mode"] == {
        "name": "mode", "type": "enum", "defaultValue": "fast", "metadata": {"options": ["fast", "slow"], "visibleWhen": {"k": 2}},
    }
    assert json.dumps(information)


def test_render_without_a_file(tmp_path):
    information = render(tmp_path, create_submodel_block("s", "", 0, 0))
    assert (information.text, information.input_ports, information.output_ports) == ("Submodel", 0, 0)


def test_render_inside_of_a_submodel(tmp_path):
    """The parameters have their default values, also while the ports have repeated indexes"""
    path = tmp_path / "neuron.spslk"
    write_submodel(path, [port("input_port", 0), {**port("input_port", 0), "id": "other"}], [],
                   "configurationValues: [{name: n, type: int, defaultValue: 2}]", "gains = [1] * n")
    neuron = create_block("neuron", "neuron_library", "neuron", 0, 0, Gains=("float[]", "gains"), Offset=("float", 0))
    assert render(tmp_path, neuron, path).input_ports == 2
    path.write_text("")  # Like a new file
    assert render(tmp_path, dummy("a"), path).input_ports == 2


@pytest.mark.parametrize("arguments, message", [
    ({"script": "a = 1\nb = missing"}, "Error in line 2 of the initialization script: NameError: name 'missing' is not defined"),
    ({"script": "a = 1\nb = ("}, "Error in line 2 of the initialization script: '(' was never closed"),
    ({"value": "typo"}, "Error in block 'a' (dummy, id a): Error evaluating property 'Value', with value 'typo': name 'typo' is not defined"),
    ({"mask": "configurationValues: [{name: k}]"}, "the parameter 1 needs a name and a type"),
    ({"mask": "configurationValues: [{name: 2k, type: int}]"}, "'2k' can not be the name of a parameter"),
    ({"mask": "configurationValues: [{name: k, type: int}, {name: k, type: int}]"}, "more than one parameter named 'k'"),
    ({"mask": "configurationvalues: []"}, "unknown keys: configurationvalues"),
    ({"mask": "a: [}"}, "Invalid mask"),
])
def test_errors_inside_of_a_submodel(tmp_path, arguments, message):
    write_simple_submodel(tmp_path / "gain.spslk", **arguments)
    error = get_error(tmp_path, {**create_submodel_block("s", "gain.spslk", 1, 1), "label": "My gain"})
    assert "In the submodel 'My gain' (submodel, id s): " in error and message in error


@pytest.mark.parametrize("block, message", [
    (create_submodel_block("s", "", 1, 1), "its file is not selected"),
    (create_submodel_block("s", "missing.spslk", 1, 1), "missing.spslk' does not exist"),
    (create_submodel_block("s", "system.pslk", 1, 1), "is not a submodel"),
    (create_submodel_block("s", "gain.spslk", 1, 1, k=("double", -1)), None),
    (create_submodel_block("s", "gain.spslk", 1, 1, k=("double", "0 - 1")), "Error evaluating parameter 'k', with value '0 - 1': the result must be at least 0"),
])
def test_errors_in_the_block(tmp_path, block, message):
    write_simple_submodel(tmp_path / "gain.spslk")
    if message is None:  # The editor already checks the numbers
        compile_submodels(tmp_path, block)
    else:
        assert message in get_error(tmp_path, block)


def test_submodel_that_contains_itself(tmp_path):
    write_submodel(tmp_path / "a.spslk", [create_submodel_block("b", "b.spslk", 0, 0)], [])
    write_submodel(tmp_path / "b.spslk", [create_submodel_block("a", "./a.spslk", 0, 0)], [])
    assert "a submodel can not contain itself: a.spslk > b.spslk > a.spslk" in get_error(tmp_path, create_submodel_block("s", "a.spslk", 0, 0))


@pytest.mark.parametrize("indexes", [(0, 0), (0, 2), (1,)])
def test_wrong_port_indexes(tmp_path, indexes):
    ports = [{**port("input_port", index, f"in{i}"), "id": f"p{i}"} for i, index in enumerate(indexes)]
    write_submodel(tmp_path / "ports.spslk", ports, [])
    assert "The input ports need different indexes" in get_error(tmp_path, create_submodel_block("s", "ports.spslk", 1, 0))


def test_input_without_link(tmp_path):
    write_simple_submodel(tmp_path / "gain.spslk")
    path = write_system(tmp_path, create_system([create_submodel_block("s", "gain.spslk", 1, 1)], []))
    result = api.compile_system(str(tmp_path / "toolkit_config.yaml"), str(path), str(tmp_path / "output.yaml"))
    assert "Input 'u' (0) of block 's' (submodel, id s) must have exactly one incoming link" in result


def test_render_with_expressions_that_can_not_be_evaluated(tmp_path):
    mask = "configurationValues: [{name: k, type: double, defaultValue: 2}]\nblockTextExpression: 'f\"k = {k}\"'"
    write_simple_submodel(tmp_path / "gain.spslk", mask=mask)
    information = render(tmp_path, create_submodel_block("s", "gain.spslk", 0, 0, k=("double", "missing")))
    assert (information.text, information.input_ports, information.output_ports) == ("k = missing", 1, 1)

    # Without the file, the block keeps its ports and parameters
    block = create_submodel_block("s", "${missing}.spslk", 2, 1, k=("double", 5))
    information = render(tmp_path, block)
    assert (information.text, information.input_ports, information.output_ports) == ("${missing}.spslk", 2, 1)
    assert {name: value.type for name, value in information.additional_properties.items()} == {"k": "double"}
    information.to_json()

    # The number of gains is known, but not the one of an expression
    def get_ports(gains):
        return render(tmp_path, create_block("neuron", "neuron_library", "neuron", 4, 1, Gains=("float[]", gains))).input_ports
    assert get_ports([1, "missing"]) == 2
    assert get_ports("missing") == 4
