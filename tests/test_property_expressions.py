import json
import os

import pytest

from pysyslink_toolkit import api
from pysyslink_toolkit.PropertyExpressions import evaluate_property
from pysyslink_toolkit.block_libraries.PropertyConversion import convert_property
from systems import DOUBLE

TEST_DIR = os.path.dirname(os.path.abspath(__file__))


def evaluate(property_type, value, variables=None, **options):
    return evaluate_property({"type": property_type, "value": value, **options}, variables or {})


@pytest.mark.parametrize("property_type, value, expected", [
    ("double", "2*k", 5.0),
    ("double", " k ", 2.5),
    ("double", "0.1", 0.1),
    ("double", 3, 3),
    ("int", "2*n", 6),
    ("int", "4/2", 2),
    ("double[]", [1, "k", "-k/2"], [1, 2.5, -1.25]),
    ("double[]", "np.linspace(0, 1, 3)", [0, 0.5, 1]),
    ("vector<double>", ["k"], [2.5]),
    ("DataType[]", ["1", "-k"], [1, -2.5]),
    ("matrix<double>", [["k", 0], ["-1/n", 1]], [[2.5, 0], [-1 / 3, 1]]),
    ("matrix<double>", "np.eye(2)", [[1, 0], [0, 1]]),
    ("complex_double[]", ["-1+2j", "-k"], [-1 + 2j, -2.5]),
    ("bool[]", ["true", "k > 2"], [True, True]),
    # The text of these is not an expression
    ("string", "k", "k"),
    ("string[]", ["k", "v(out)"], ["k", "v(out)"]),
    ("enum[]", ["double"], ["double"]),
    ("enum(FullySupportedSignalValueType)", "double", "double"),
    # Except for the parts inside of ${}
    ("string", "${n}", "3"),
    ("string", "a_${n + 1}_${text}", "a_4_int"),
    ("string", "$${n} $n {n}", "${n} $n {n}"),
    ("string[]", ["${text}", "n"], ["int", "n"]),
    ("enum", "${text}", "int"),
    ("enum(FullySupportedSignalValueType)", "${text}", "int"),
    ("file", "data/${text}.csv", "data/int.csv"),
    ("code", "${n}", "${n}"),
])
def test_expressions(property_type, value, expected):
    result = evaluate(property_type, value, {"k": 2.5, "n": 3, "text": "int"})
    assert result == expected
    assert type(result) is type(expected)


def test_functions_and_precedence_of_the_script_variables():
    assert evaluate("double", "sin(pi/2) + sqrt(4)") == pytest.approx(3)
    assert evaluate("double", "math.exp(0)") == 1
    assert evaluate("double", "pi", {"pi": 3}) == 3


@pytest.mark.parametrize("property_type, value, options, message", [
    ("double", "missing", {}, "'missing' is not defined"),
    ("double[]", [1, "2*missing"], {}, r"'2\*missing'.*'missing' is not defined"),
    ("double", "[1, 2]", {}, "must be a number"),
    ("double", "1,5", {}, "must be a number"),
    ("int", "5/2", {}, "must be an integer"),
    ("int", "inf", {}, "must be an integer"),
    ("int", "1 - 1", {"min": 1}, "at least 1"),
    ("string", "a${missing}", {}, r"'\$\{missing\}': name 'missing' is not defined"),
    ("enum", "${'c'}", {"options": ["a", {"label": "B", "value": "b"}]}, "must be one of a, b, but it is 'c'"),
    ("int[]", ["3"], {"metadata": {"max": 2}}, "at most 2"),
])
def test_errors(property_type, value, options, message):
    with pytest.raises(Exception, match=message):
        evaluate(property_type, value, **options)


def test_not_integer_values_are_not_truncated():
    assert convert_property("N", "int", 2.0) == ("N[int]", 2)
    with pytest.raises(ValueError):
        convert_property("N", "int", 2.5)


def make_model(tmp_path, *properties):
    (tmp_path / "init.py").write_text("tau = 2.0\n", encoding="utf-8")
    config = tmp_path / "toolkit_config.yaml"
    config.write_text(f"plugin_paths: ['{TEST_DIR}/plugins']", encoding="utf-8")
    blocks = [{
        "id": f"b{i}", "label": f"Block {i}", "inputPorts": 0, "outputPorts": 0, "inputPortTypes": [],
        "outputPortTypes": [], "blockLibrary": "scope_library", "blockType": "scope", "properties": p,
    } for i, p in enumerate(properties)]
    model = tmp_path / "model.pslk"
    model.write_text(json.dumps({
        "simulation_configuration": "", "initialization_python_script_path": "init.py",
        "toolkit_configuration_path": "toolkit_config.yaml", "blocks": blocks, "links": [], "subsystems": [],
    }), encoding="utf-8")
    return str(config), str(model), blocks


def test_error_in_a_block_does_not_affect_the_others(tmp_path):
    config, model, blocks = make_model(
        tmp_path,
        {"InputPortNumber": {"type": "int", "value": "tau + 1"}},
        {"InputPortNumber": {"type": "int", "value": "typo"}},
    )
    assert api.get_block_render_information(config, blocks[0], model).input_ports == 3
    # The ports of the second one can not be known, so it keeps the ones that it has
    blocks[1].update(inputPorts=1, inputPortTypes=[DOUBLE])
    information = api.get_block_render_information(config, blocks[1], model)
    assert information.input_ports == len(information.input_port_types) == len(information.input_port_labels) == 1
    with pytest.raises(api.BlockHtmlError, match="'typo' is not defined"):
        api.get_block_html(config, blocks[1], model)
