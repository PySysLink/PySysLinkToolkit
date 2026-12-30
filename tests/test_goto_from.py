import pytest
import yaml

from pysyslink_toolkit import api
from pysyslink_toolkit.compile_system import compile_pslk_to_yaml
from systems import create_block, create_link, create_submodel_block, create_subsystem, create_system, write_submodel, write_system
from test_api import compile_system, dummy, get_links

INHERITED = {"port_category": "Inherited", "inheritance_group": 0}


def goto(block_id, tag):
    return {**create_block(block_id, "routing_library", "goto", 1, 0, Tag=("string", tag)), "inputPortTypes": [INHERITED]}


def from_(block_id, tag):
    return {**create_block(block_id, "routing_library", "from", 0, 1, Tag=("string", tag)), "outputPortTypes": [INHERITED]}


def port(block_id, block_type, index):
    return create_block(
        block_id, "subsystems_library", block_type, block_type == "output_port", block_type == "input_port", PortIndex=("int", index)
    )


def compile_blocks(directory, blocks, links, subsystems=(), script=None):
    system = compile_system(write_system(directory, create_system(blocks, links, subsystems), script))
    assert len({link["Id[string]"] for link in system["Links"]}) == len(system["Links"])
    return {block["Id[string]"] for block in system["Blocks"]}, get_links(system)


def test_goto_with_several_froms(tmp_path):
    blocks = [dummy("a"), goto("g", "speed"), from_("f1", "speed"), from_("f2", "speed"), from_("unused", "speed"), dummy("b")]
    links = [create_link("a", 2, ("g", 0), ("a", 0)), create_link("f1", 0, ("b", 0), ("a", 1)), create_link("f2", 0, ("b", 1))]
    assert compile_blocks(tmp_path, blocks, links) == (
        {"a", "b"}, {("a", 2, "a", 0), ("a", 2, "b", 0), ("a", 2, "a", 1), ("a", 2, "b", 1)}
    )


def test_goto_without_froms(tmp_path):
    assert compile_blocks(tmp_path, [dummy("a"), goto("g", "x")], [create_link("a", 0, ("g", 0))]) == ({"a"}, set())


def test_from_connected_to_a_goto(tmp_path):
    blocks = [goto("g2", "y"), from_("f2", "y"), from_("f1", "x"), goto("g1", "x"), dummy("a")]
    links = [create_link("f2", 0, ("a", 0)), create_link("f1", 0, ("g2", 0), ("a", 1)), create_link("a", 1, ("g1", 0))]
    assert compile_blocks(tmp_path, blocks, links) == ({"a"}, {("a", 1, "a", 0), ("a", 1, "a", 1)})


def test_tags_can_have_expressions(tmp_path):
    blocks = [dummy("a"), goto("g", "axis_${n}"), from_("f", "axis_2")]
    links = [create_link("a", 0, ("g", 0)), create_link("f", 0, ("a", 1))]
    assert compile_blocks(tmp_path, blocks, links, script="n = 2")[1] == {("a", 0, "a", 1)}


# The ports of the subsystem are connected with goto and from blocks, both inside and outside, with the same tag
INNER_BLOCKS = [
    port("in", "input_port", 0), port("out", "output_port", 0), port("direct", "output_port", 1), dummy("d"),
    goto("g", "x"), from_("f1", "x"), from_("f2", "x"), goto("g2", "y"), from_("f3", "y"),
]
INNER_LINKS = [
    create_link("in", 0, ("g", 0)), create_link("f1", 0, ("d", 0), ("d", 1)), create_link("f2", 0, ("direct", 0)),
    create_link("d", 1, ("g2", 0)), create_link("f3", 0, ("out", 0)),
]
OUTER_LINKS = [
    create_link("a", 0, ("g", 0)), create_link("f", 0, ("s", 0)),
    create_link("s", 0, ("go", 0)), create_link("fo", 0, ("a", 0)), create_link("s", 1, ("a", 1)),
]
OUTER_BLOCKS = [dummy("a"), goto("g", "x"), from_("f", "x"), goto("go", "y"), from_("fo", "y")]
NESTED_RESULT = (
    {"a", "s_d"}, {("a", 0, "s_d", 0), ("a", 0, "s_d", 1), ("s_d", 1, "a", 0), ("a", 0, "a", 1)}
)


def test_each_subsystem_has_its_own_tags(tmp_path):
    subsystem = create_subsystem("s", 1, 2, INNER_BLOCKS, INNER_LINKS)
    assert compile_blocks(tmp_path, OUTER_BLOCKS, OUTER_LINKS, [subsystem]) == NESTED_RESULT


def test_each_submodel_has_its_own_tags(tmp_path):
    write_submodel(tmp_path / "sub.spslk", INNER_BLOCKS, INNER_LINKS)
    blocks = [*OUTER_BLOCKS, create_submodel_block("s", "sub.spslk", 1, 2)]
    assert compile_blocks(tmp_path, blocks, OUTER_LINKS) == NESTED_RESULT


@pytest.mark.parametrize("blocks, links, message", [
    ([from_("f", "x")], [], r"'f' \(from, id f\) needs a goto block with the tag 'x' in the same system"),
    ([goto("g", "x")], [], r"'g' \(goto, id g\), with the tag 'x', has nothing connected"),
    ([goto("g", "x"), goto("h", "x")], [create_link("a", 0, ("g", 0), ("h", 0))], r"'g' \(goto, id g\) and 'h' \(goto, id h\) have the same tag 'x'"),
    ([goto("g", "x"), from_("f", "x")], [create_link("f", 0, ("g", 0))], r"'f' \(from, id f\) has no source.*loop"),
])
def test_errors(tmp_path, blocks, links, message):
    path = write_system(tmp_path, create_system([dummy("a"), *blocks], links))
    with pytest.raises(ValueError, match=message):
        compile_pslk_to_yaml(str(path), str(tmp_path / "toolkit_config.yaml"), str(tmp_path / "out.yaml"))


def test_goto_of_other_system_is_not_used(tmp_path):
    subsystem = create_subsystem("s", 0, 0, [from_("f", "x")], [])
    path = write_system(tmp_path, create_system([dummy("a"), goto("g", "x")], [create_link("a", 0, ("g", 0))], [subsystem]))
    with pytest.raises(ValueError, match="needs a goto block"):
        compile_pslk_to_yaml(str(path), str(tmp_path / "toolkit_config.yaml"), str(tmp_path / "out.yaml"))


@pytest.mark.parametrize("block, ports", [(goto("g", "speed"), (1, 0)), (from_("f", "speed"), (0, 1))])
def test_render_information(tmp_path, block, ports):
    path = write_system(tmp_path, create_system([block], []))
    information = api.get_block_render_information(str(tmp_path / "toolkit_config.yaml"), block, str(path)).to_dict()
    assert (information["shape"], information["text"]) == ("tag", "speed")
    assert (information["input_ports"], information["output_ports"]) == ports


def test_blocks_are_in_the_palette(tmp_path):
    (tmp_path / "toolkit_config.yaml").write_text(yaml.safe_dump({"plugin_paths": []}))
    libraries = {library["name"]: library for library in api.get_available_block_libraries_with_previews(str(tmp_path / "toolkit_config.yaml"))}
    assert [block["name"] for block in libraries["routing_library"]["blockTypes"]] == ["goto", "from"]
    assert libraries["routing_library"]["blockTypes"][0]["previewRenderInformation"]["shape"] == "tag"


def feedthrough(subsystem_id):
    """The input 0 is connected to the output 1, and the input 1 to the output 0 through a block"""
    blocks = [port("i0", "input_port", 0), port("i1", "input_port", 1), port("o0", "output_port", 0), port("o1", "output_port", 1), dummy("d")]
    links = [create_link("i0", 0, ("o1", 0)), create_link("i1", 0, ("d", 0)), create_link("d", 0, ("o0", 0))]
    return create_subsystem(subsystem_id, 2, 2, blocks, links)


def test_signal_that_goes_through_a_subsystem_again(tmp_path):
    links = [create_link("a", 0, ("s", 1)), create_link("s", 0, ("s", 0)), create_link("s", 1, ("a", 0))]
    result = compile_blocks(tmp_path, [dummy("a")], links, [feedthrough("s")])
    assert result == ({"a", "s_d"}, {("a", 0, "s_d", 0), ("s_d", 0, "a", 0)})


def test_input_connected_to_an_output_in_nested_subsystems(tmp_path):
    outer = create_subsystem(
        "o", 1, 2, [port("in", "input_port", 0), port("out", "output_port", 0), port("out2", "output_port", 1)],
        [create_link("in", 0, ("s", 0), ("s", 1)), create_link("s", 1, ("out", 0)), create_link("s", 0, ("out2", 0))],
    )
    outer["jsonData"]["subsystems"] = [feedthrough("s")]
    links = [create_link("a", 0, ("o", 0)), create_link("o", 0, ("a", 0)), create_link("o", 1, ("a", 1))]
    result = compile_blocks(tmp_path, [dummy("a")], links, [outer])
    assert result == ({"a", "o_s_d"}, {("a", 0, "a", 0), ("a", 0, "o_s_d", 0), ("o_s_d", 0, "a", 1)})


def test_signal_that_only_goes_through_the_subsystem(tmp_path):
    links = [create_link("a", 0, ("s", 1)), create_link("s", 1, ("s", 0), ("a", 0))]
    path = write_system(tmp_path, create_system([dummy("a")], links, [feedthrough("s")]))
    with pytest.raises(ValueError, match="is a loop without any source"):
        compile_pslk_to_yaml(str(path), str(tmp_path / "toolkit_config.yaml"), str(tmp_path / "out.yaml"))
