from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlock, LowLevelBlockStructure, LowLevelLink
from pysyslink_toolkit.block_libraries.PropertyConversion import convert_property


@dataclass(frozen=True)
class Signal:
    """An output of a block of the composition, or an input of the composed block when block_id is None."""

    block_id: str | None
    port: int
    data_type: str


class BlockComposition:
    """
    Builds the low level blocks and links of a high level block:

        composition = BlockComposition(high_level_block)
        u = composition.inputs[0]
        x = composition.add("integrator", "BasicBlocks/Integrator", [u], {"InitialValue": ("double", 1)})
        y = composition.add("sum", "BasicBlocks/Adder", [u, x], {"Gains": ("double[]", [1, 1])})
        composition.set_output(0, y)
        return composition.build()

    The ids of the low level blocks are the one of the high level block and the given name: "block1/sum".
    """

    def __init__(self, high_level_block: HighLevelBlock, block_type: str = "BasicCpp"):
        self._high_level_block = high_level_block
        self._block_type = block_type
        self._blocks: Dict[str, LowLevelBlock] = {}
        self._links: List[LowLevelLink] = []
        self._port_map: Dict[Tuple[str, int], Any] = {
            ("input", i): [] for i in range(len(high_level_block.input_port_types))
        }
        self.inputs = [
            Signal(None, i, port_type.signal_value_type.value)
            for i, port_type in enumerate(high_level_block.input_port_types)
        ]

    def add(
        self,
        name: str,
        block_class: str,
        inputs: List[Signal | str],
        configuration: Dict[str, Tuple[str, Any]] | None = None,
        output_type: str | None = None,
    ) -> Signal:
        """
        Adds a block with one output and returns it. The configuration values are (type, value) pairs. The type of the
        output is the one of the first input unless output_type is given.

        In a loop there is an input that does not exist yet. Give its type instead, and use connect afterwards.
        """
        block_id = f"{self._high_level_block.id}/{name}"
        if block_id in self._blocks:
            raise ValueError(f"There are two blocks named {name}")
        input_types = [signal.data_type if isinstance(signal, Signal) else signal for signal in inputs]
        output_type = output_type or input_types[0]
        self._blocks[block_id] = LowLevelBlock(
            id=block_id,
            name=f"{self._high_level_block.label}/{name}",
            block_type=self._block_type,
            block_class=block_class,
            input_port_number=len(inputs),
            input_port_types=[f"FullySupportedSignalValue.{input_type}" for input_type in input_types],
            output_port_number=1,
            output_port_types=[f"FullySupportedSignalValue.{output_type}"],
            **dict(convert_property(key, *type_and_value) for key, type_and_value in (configuration or {}).items()),
        )
        output = Signal(block_id, 0, output_type)
        for port, signal in enumerate(inputs):
            if isinstance(signal, Signal):
                self.connect(signal, output, port)
        return output

    def connect(self, source: Signal, destination: Signal, port: int = 0) -> None:
        """Connects source to an input port of the block whose output is destination."""
        if source.block_id is None:
            self._port_map[("input", source.port)].append((destination.block_id, port))
            return
        link_id = f"{destination.block_id}/link{port}"
        self._links.append(LowLevelLink(link_id, link_id, source.block_id, source.port, destination.block_id, port))

    def set_output(self, port: int, signal: Signal) -> None:
        if signal.block_id is None:
            raise ValueError("An input can not be directly an output, there has to be a block between them")
        self._port_map[("output", port)] = (signal.block_id, signal.port)

    def build(self) -> LowLevelBlockStructure:
        return LowLevelBlockStructure(list(self._blocks.values()), self._links, self._port_map)
