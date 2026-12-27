import pysyslink_toolkit
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlock, LowLevelBlockStructure, LowLevelLink

DOUBLE = "FullySupportedSignalValue.double"


class NeuronPlugin(pysyslink_toolkit.BlockLibraryPlugin):
    """Its block is compiled to several low level blocks: a gain for each input, an offset, and the sum of all of them"""

    def _compile_block(self, high_level_block: HighLevelBlock, pslk_path: str) -> LowLevelBlockStructure:
        gains = high_level_block.properties["Gains"]["value"]

        def create_block(name, block_class, inputs, **configuration):
            return LowLevelBlock(
                id=f"{high_level_block.id}_{name}", name=name, block_type="BasicCpp",
                block_class=f"BasicBlocks/{block_class}", input_port_number=inputs, input_port_types=[DOUBLE] * inputs,
                output_port_number=1, output_port_types=[DOUBLE], **configuration,
            )

        adder = create_block("adder", "Adder", len(gains) + 1, **{"Gains[vector<double>]": [1.0] * (len(gains) + 1)})
        terms = [
            *(create_block(f"gain{i}", "Gain", 1, **{"Gain[double]": float(gain)}) for i, gain in enumerate(gains)),
            create_block("offset", "Constant", 0, **{"Value[double]": float(high_level_block.properties["Offset"]["value"])}),
        ]
        links = [
            LowLevelLink(
                id=f"{high_level_block.id}_link{i}", name=f"link{i}", source_block_id=term.id, source_port_idx=0,
                destination_block_id=adder.id, destination_port_idx=i,
            )
            for i, term in enumerate(terms)
        ]
        port_map = {("input", i): (terms[i].id, 0) for i in range(len(gains))}
        port_map[("output", 0)] = (adder.id, 0)
        return LowLevelBlockStructure([*terms, adder], links, port_map)
