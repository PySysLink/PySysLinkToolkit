import os

from pysyslink_toolkit.block_libraries import ParseBlockLibraries


def test_a_definition_is_only_read_again_after_a_change(tmp_path, monkeypatch):
    reads = []
    load = ParseBlockLibraries.load_yaml_file
    monkeypatch.setattr(ParseBlockLibraries, "load_yaml_file", lambda path: reads.append(path) or load(path))
    path = str(tmp_path / "plugin.pslkblp.yaml")

    def write(text, time):
        with open(path, "w") as file:
            file.write(text)
        os.utime(path, (time, time))

    write("names: [a]", 1000)
    definition = ParseBlockLibraries._load_plugin_definition(path)
    definition["names"].append("modified by who used it")
    assert ParseBlockLibraries._load_plugin_definition(path) == {"names": ["a"]}
    assert len(reads) == 1

    write("names: [b]", 2000)
    assert ParseBlockLibraries._load_plugin_definition(path) == {"names": ["b"]}
    assert len(reads) == 2
