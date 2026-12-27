from typing import Any, Dict, List, Tuple


class LowLevelBlock:
    def __init__(self, id: str, name: str, block_type: str, block_class: str,
                 input_port_number: int, input_port_types: List[str], output_port_number: int, output_port_types: List[str], **kwargs):
        self.id = id
        self.name = name
        self.block_type = block_type
        self.block_class = block_class
        self.input_port_number = input_port_number
        self.input_port_types: List[str] = input_port_types
        self.output_port_number = output_port_number
        self.output_port_types: List[str] = output_port_types
        self.extra = kwargs  # Any additional block-specific properties

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "Id[string]": self.id,
            "Name[string]": self.name,
            "BlockType[string]": self.block_type,
            "BlockClass[string]": self.block_class,
            "InputPortNumber[int]": self.input_port_number,
            "InputPortTypes[vector<string>]": self.input_port_types,
            "OutputPortNumber[int]": self.output_port_number,
            "OutputPortTypes[vector<string>]": self.output_port_types,
        }
        self.extra.update(d) ## To avoid overriding things like OutputPortTypes[vector<string>]
        return self.extra

class LowLevelLink:
    def __init__(
        self,
        id: str,
        name: str,
        source_block_id: str,
        source_port_idx: int,
        destination_block_id: str,
        destination_port_idx: int,
    ):
        self.id = id
        self.name = name
        self.source_block_id = source_block_id
        self.source_port_idx = source_port_idx
        self.destination_block_id = destination_block_id
        self.destination_port_idx = destination_port_idx

    def to_dict(self) -> Dict[str, Any]:
        return {
            "Id[string]": self.id,
            "Name[string]": self.name,
            "SourceBlockId[string]": self.source_block_id,
            "SourcePortIdx[int]": self.source_port_idx,
            "DestinationBlockId[string]": self.destination_block_id,
            "DestinationPortIdx[int]": self.destination_port_idx,
        }

class LowLevelBlockStructure:
    def __init__(
        self,
        blocks: List[LowLevelBlock],
        links: List[LowLevelLink],
        port_map: Dict[Tuple[str, int], Tuple[str, int] | List[Tuple[str, int]]],
    ):
        """
        port_map: maps (high_level_port_type, port_index) -> (low_level_block_id, low_level_port_index)
        Example: {("input", 0): ("sum1", 1), ("output", 0): ("display1", 0)}
        An input can go to several low level ports, with a list: {("input", 0): [("sum1", 1), ("gain1", 0)]}
        """
        self.blocks = blocks
        self.links = links
        self.port_map = port_map

    def to_dict(self) -> Dict[str, Any]:
        return {
            "Blocks": [block.to_dict() for block in self.blocks],
            "Links": [link.to_dict() for link in self.links],
            "PortMap": {
                f"{ptype}_{pidx}": (
                    [{"block_id": bid, "port_idx": lidx} for bid, lidx in port]
                    if isinstance(port, list)
                    else {"block_id": port[0], "port_idx": port[1]}
                )
                for (ptype, pidx), port in self.port_map.items()
            },
        }