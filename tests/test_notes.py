import pytest

from pysyslink_toolkit import api
from systems import create_block, create_link, create_submodel_block, create_subsystem, create_system, write_submodel, write_system
from test_api import compile_system, dummy, get_links

TEXT = "Speed of the motor, $\\dot{x} = ${undefined}$\n$$\\frac{a}{b}$$"


def note(block_id="n", text=TEXT):
    return create_block(block_id, "annotations_library", "note", 0, 0, Text=("multiline", text))


def test_notes_are_not_compiled(tmp_path):
    link = create_link("a", 0, ("a", 0))
    write_submodel(tmp_path / "sub.spslk", [dummy("a"), note()], [link])
    system = compile_system(write_system(tmp_path, create_system(
        [dummy("a"), note(), create_submodel_block("m", "sub.spslk", 0, 0)], [link],
        [create_subsystem("s", 0, 0, [dummy("a"), note()], [link])],
    )))
    assert {block["Id[string]"] for block in system["Blocks"]} == {"a", "s_a", "m_a"}
    assert get_links(system) == {("a", 0, "a", 0), ("s_a", 0, "s_a", 0), ("m_a", 0, "m_a", 0)}


def test_notes_with_errors_are_also_discarded(tmp_path):
    broken = {"blockLibrary": "annotations_library", "blockType": "note", "id": "n"}
    system = compile_system(write_system(tmp_path, create_system([dummy("a"), broken], [create_link("a", 0, ("a", 0))])))
    assert len(system["Blocks"]) == 1


@pytest.mark.parametrize("text", [TEXT, "", "true", "1 + 1"])
def test_the_text_is_drawn_as_it_is_written(tmp_path, text):
    information = api.get_block_render_information(None, note(text=text), write_system(tmp_path, create_system([], [])))
    assert information.text == text
    assert (information.shape.value, information.input_ports, information.output_ports) == ("note", 0, 0)
    assert information.max_height > 1000


def test_notes_are_in_the_palette():
    libraries = {library["name"]: library for library in api.get_available_block_libraries_with_previews(None)}
    [block_type] = libraries["annotations_library"]["blockTypes"]
    assert "$e^{i\\pi}" in block_type["previewRenderInformation"]["text"]
    structure = next(c for c in api.get_block_palette(None)["categories"] if c["name"] == "Structure")
    assert [s["name"] for s in structure["subcategories"]] == ["Subsystems", "Annotations"]
