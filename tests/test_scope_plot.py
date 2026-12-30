import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

import pysyslink_toolkit
from pysyslink_toolkit import BlockHtmlError
from pysyslink_toolkit.block_libraries.ParseBlockLibraries import load_block_library_plugins_from_paths


def scope_plugin():
    return next(
        plugin for plugin in load_block_library_plugins_from_paths([])
        if plugin.block_library_plugin_config.pluginName == "scope_plugin"
    )


def default_script():
    library = scope_plugin().block_library_plugin_config.blockLibraries[0]
    return library.blockTypes[0].configurationValues["PlotScript"].defaultValue


class Model:
    def __init__(self, directory):
        self.path = directory / "model.pslk"
        self.output = directory / "output.json"
        (directory / "options.yaml").write_text("SaveToJson: true\nOutputJsonFile: output.json\n")
        self.config = str(directory / "toolkit.yaml")
        (directory / "toolkit.yaml").write_text("plugin_paths: []\n")
        (directory / "init.py").write_text("LIMIT = 1.5\n")
        self.path.write_text(json.dumps({
            "simulation_configuration": "options.yaml",
            "initialization_python_script_path": "init.py",
            "toolkit_configuration_path": "",
            "blocks": [], "links": [], "subsystems": [],
        }))
        self.write_output([[0, 1, 2], [3, 4, 5]])

    def write_output(self, inputs):
        self.output.write_text(json.dumps({"Displays": {
            "BasicCppBlock/scope" + (f"_{i}" if i else ""): {"times": list(range(len(values))), "values": values}
            for i, values in enumerate(inputs)
        }}))

    def block(self, inputs=2, **properties):
        types = {"PlotScript": "code", "PlotFormat": "enum", "PlotTheme": "enum", "CustomPlot": "bool"}
        port = {"port_category": "Inherited", "inheritance_group": 0,
                "supported_port_types_for_inheritance": ["FullySupportedSignalValueType.Any"]}
        return {
            "id": "scope", "label": "scope", "blockLibrary": "scope_library", "blockType": "scope",
            "inputPorts": inputs, "outputPorts": 0, "inputPortTypes": [port] * inputs, "outputPortTypes": [],
            "properties": {
                "InputPortNumber": {"type": "int", "value": inputs},
                **{name: {"type": types[name], "value": value} for name, value in properties.items()},
            },
        }

    def html(self, script=None, plot_format="static", plot_theme=None, theme="light", **arguments):
        properties = {"PlotFormat": plot_format}
        if plot_theme is not None:
            properties["PlotTheme"] = plot_theme
        if script is not None:
            properties.update(CustomPlot=True, PlotScript=script)
        return pysyslink_toolkit.get_block_html(self.config, self.block(**arguments, **properties), str(self.path), theme=theme)


@pytest.fixture
def model(tmp_path):
    return Model(tmp_path)


def paths(html):
    return re.findall(r'<path d="([^"]+)" clip-path', html)


def test_scope_inside_of_subsystems(model):
    """The compiled block has the ids of the subsystems"""
    output = json.loads(model.output.read_text())["Displays"]
    model.output.write_text(json.dumps({"Displays": {
        name.replace("/scope", "/outer_inner_scope"): display for name, display in output.items()
    }}))
    block = model.block(PlotFormat="static")
    html = pysyslink_toolkit.get_block_html(model.config, block, str(model.path), ["outer", "inner"])
    assert len(paths(html)) == 2
    assert not paths(pysyslink_toolkit.get_block_html(model.config, block, str(model.path)))
    assert block["id"] == "scope"


def test_default_script_draws_the_default_plot(model):
    default = model.html()
    assert len(paths(default)) == 2
    assert paths(model.html(default_script())) == paths(default)
    assert 'id="legend_1"' in default

    single = model.html(inputs=1)
    assert paths(model.html(default_script(), inputs=1)) == paths(single)
    assert "legend_1" not in single


def test_formats(model):
    for script in (None, default_script()):
        assert "mpld3" in model.html(script, "interactive")
        static = model.html(script, "static")
        assert static.startswith("<svg") and "mpld3" not in static


def test_scopes_without_the_new_properties(model):
    block = model.block()
    assert "mpld3" in pysyslink_toolkit.get_block_html(model.config, block, str(model.path))

    render = pysyslink_toolkit.get_block_render_information(model.config, block, str(model.path)).to_dict()
    added = render["additional_properties"]
    assert set(added) == {"PlotFormat", "PlotTheme", "CustomPlot", "PlotScript"}
    assert added["PlotTheme"]["defaultValue"] == "auto"
    assert added["CustomPlot"]["defaultValue"] is False
    assert added["PlotScript"]["metadata"]["visibleWhen"] == {"CustomPlot": True}

    complete = model.block(PlotFormat="static", PlotTheme="auto", CustomPlot=True, PlotScript="")
    render = pysyslink_toolkit.get_block_render_information(model.config, complete, str(model.path)).to_dict()
    assert render["additional_properties"] == {}


def test_names_available_in_the_script(model):
    (model.path.parent / "helper.py").write_text("NAME = 'from helper'\n")
    model.html("""
import os, helper
assert helper.NAME == 'from helper'
assert os.path.isfile('model.pslk')
assert LIMIT == 1.5
assert [s.label for s in signals] == ['Input 1', 'Input 2']
assert isinstance(signals[1].values, np.ndarray)
assert signals[1].values.tolist() == [3, 4, 5]
assert signals[1].time.tolist() == [0.0, 1.0, 2.0]
plt.plot([1])
""")


def test_signal_types(model):
    model.write_output([[{"real": 1, "imag": 2}], [[[1, 2, 3], [4, 5, 6]]]])
    model.html("""
assert signals[0].values[0] == 1 + 2j
assert signals[1].values.shape == (1, 2, 3)
plt.plot([1])
""")


def test_several_figures(model):
    assert model.html("plt.plot([1])\nplt.figure()\nplt.plot([2])").count("<svg") == 2


@pytest.mark.parametrize("script", [
    "plt.subplot(projection='3d').plot([1, 2], [1, 2], [1, 2])",
    "plt.subplot(projection='polar').plot([1, 2], [1, 2])",
])
def test_static_plot_if_it_cannot_be_interactive(model, script):
    html = model.html(script, "interactive")
    assert "cannot be interactive" in html and "<svg" in html and "mpld3" not in html


@pytest.mark.parametrize("script, message", [
    ("x = 1\n\nplt.plot(missing)", "Line 3: NameError: name 'missing' is not defined\n    plt.plot(missing)"),
    ("def f():\n    raise ValueError('bad')\nf()", "Line 2: ValueError: bad\n    raise ValueError('bad')"),
    ("plt.plot([1, 2], [1])", "Line 1: ValueError: x and y must have same first dimension"),
    ("x = 1\nplt.plot(", "Line 2: SyntaxError: '(' was never closed"),
    ("import sys\nsys.exit(3)", "Line 2: SystemExit: 3"),
    ("x = 1", "did not draw anything"),
    ("", "did not draw anything"),
])
def test_errors(model, script, message):
    with pytest.raises(BlockHtmlError) as error:
        model.html(script)
    assert message in str(error.value)
    assert "Traceback" not in str(error.value)


def test_crash_of_the_process(model):
    with pytest.raises(BlockHtmlError, match="process that draws the plot failed"):
        model.html("import os\nos._exit(1)")


def test_endless_loop_is_stopped(model):
    start = time.monotonic()
    with pytest.raises(BlockHtmlError, match="did not finish in 5 seconds"):
        model.html("while True:\n    pass")
    assert time.monotonic() - start < 12


def test_printing_does_not_disturb(model, caplog):
    caplog.set_level("DEBUG", logger="pysyslink.toolkit.render")
    assert model.html("print('hello')\nplt.plot([1])\nplt.show()").startswith("<svg")
    assert "Output of the plot script: hello" in caplog.text


def test_without_data(model):
    model.write_output([])
    assert "Run the simulation" in model.html(default_script())
    model.output.unlink()
    assert "not found" in model.html(default_script())


def test_default_plots_do_not_accumulate(model):
    from matplotlib import pyplot
    before = pyplot.get_fignums()
    model.html(plot_format="interactive")
    assert pyplot.get_fignums() == before


# ---------- The names of the signals ----------

def link(source, target, source_port=0, target_port=0, **values):
    return {
        "id": f"{source}{target}{target_port}", "sourceId": source, "sourcePort": source_port, "sourceX": 0, "sourceY": 0,
        "segmentNode": {"id": "s", "orientation": "Horizontal", "xOrY": 0, "children": []},
        "targetNodes": {"s": {"targetId": target, "port": target_port, "x": 0, "y": 0}}, **values,
    }


def element(id, outputs=1, **values):
    return {"id": id, "label": f"Name of {id}", "outputPorts": outputs, **values}


def write_system(model, blocks, links, subsystems=(), parent=None):
    system = json.loads(model.path.read_text())
    inner = {"blocks": blocks, "links": links, "subsystems": list(subsystems)}
    system.update({"subsystems": [{**element(parent), "jsonData": inner}]} if parent else inner)
    model.path.write_text(json.dumps(system))


def labels(model, parent_ids=(), **arguments):
    script = "import json\nraise ValueError(json.dumps([s.label for s in signals]))"
    block = model.block(CustomPlot=True, PlotScript=script, **arguments)
    with pytest.raises(BlockHtmlError) as error:
        pysyslink_toolkit.get_block_html(model.config, block, str(model.path), parent_ids)
    return json.loads(re.search(r"\[.*\]", str(error.value).splitlines()[0]).group())


def test_names_of_the_signals(model):
    model.write_output([[0, 1]] * 6)
    tag = {"blockLibrary": "routing_library", "properties": {"Tag": {"type": "string", "value": "speed"}}}
    named_ports = {"subsystemRenderInformation": {"output_port_labels": ["x", None]}}
    write_system(model, [element("a"), element("b", 2), element("f", **tag)], [
        link("a", "scope", 0, 0, name="torque"), link("a", "scope", 0, 1, name=""), link("b", "scope", 1, 2),
        link("f", "scope", 0, 3), link("sub", "scope", 0, 4), link("a", "other"),
    ], [element("sub", 2, **named_ports)])
    assert labels(model, inputs=6) == ["torque", "Name of a", "Name of b 2", "speed", "Name of sub x", "Input 6"]


def test_names_of_the_signals_in_a_subsystem(model):
    display = json.loads(model.output.read_text())["Displays"]["BasicCppBlock/scope"]
    model.output.write_text(json.dumps({"Displays": {"BasicCppBlock/outer_scope": display}}))
    write_system(model, [element("a")], [link("a", "scope")], parent="outer")
    assert labels(model, ["outer"], inputs=1) == ["Name of a"]


@pytest.mark.parametrize("plot_format", ["static", "interactive"])
@pytest.mark.parametrize("name", ["speed", "_x", "$\\dot{x}_1$ (rad/s)", "$$x$$", "$\\unknown{x}$", "5 $", "<b>&"])
def test_any_name_can_be_drawn(model, name, plot_format):
    write_system(model, [element("a")], [link("a", "scope", name=name)])
    assert len(model.html(inputs=1, plot_format=plot_format)) > 1000


def test_legend_of_one_signal(model):
    """The name of its block does not say anything new"""
    for name, has_legend in (("", False), ("speed", True), ("_x", True)):
        write_system(model, [element("a")], [link("a", "scope", name=name)])
        assert ('id="legend_1"' in model.html(inputs=1)) == has_legend


def test_scope_in_an_empty_file(model):
    write_system(model, [], [])
    assert labels(model) == ["Input 1", "Input 2"]


BACKGROUNDS = {"light": "#ffffff", "dark": "#1f1f1f"}


@pytest.mark.parametrize("plot_format", ["static", "interactive"])
@pytest.mark.parametrize("script", [None, "plt.plot(signals[0].time, signals[0].values)"])
def test_themes(model, script, plot_format):
    for plot_theme, theme, expected in (
        (None, "light", "light"), (None, "dark", "dark"), ("light", "dark", "light"), ("dark", "light", "dark"), ("auto", "light", "light"), ("auto", "dark", "dark"),
    ):
        html = model.html(script, plot_format, plot_theme=plot_theme, theme=theme)
        found = [name for name, color in BACKGROUNDS.items() if color in html]
        assert found == [expected], (plot_theme, theme)


def test_script_chooses_colors(model):
    """The colors of the user are used, also the ones of the initialization script"""
    script = """
assert plot_theme == 'dark'
assert plt.rcParams['text.color'] == '#123456'
plt.figure(facecolor='#abcdef')
plt.plot(signals[0].time, signals[0].values, color='black')
"""
    (model.path.parent / "init.py").write_text("import matplotlib.pyplot as plt\nplt.rcParams['text.color'] = '#123456'\n")
    for plot_format in ("static", "interactive"):
        html = model.html(script, plot_format, plot_theme="dark").lower()
        assert "#abcdef" in html and "#000000" in html


def test_themes_at_the_same_time(model):
    """The server draws each plot in a thread, and matplotlib has one style for all of them"""
    themes = ["light", "dark"] * 8
    with ThreadPoolExecutor(8) as pool:
        plots = list(pool.map(lambda theme: model.html(plot_theme=theme), themes))
    for theme, plot in zip(themes, plots):
        assert [name for name, color in BACKGROUNDS.items() if color in plot] == [theme]
