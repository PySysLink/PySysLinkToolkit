from __future__ import annotations

from enum import Enum
import json
import os
import runpy
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple
from pysyslink_toolkit.ConfigurationFiles import INITIALIZATION_SCRIPT, get_configuration_file
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock, describe_block, describe_block_data
from pysyslink_toolkit.PortType import PortCategory, PortType, PortType
from pysyslink_toolkit.logs import get_logger
from pysyslink_toolkit.submodels.Submodel import (
    SUBMODEL_LIBRARY, is_submodel_block, load_submodel_of_block, make_block_paths_absolute
)

ports_log = get_logger("ports")

# Library of the goto and from blocks
ROUTING_LIBRARY = "routing_library"
# Library of the notes, that are only for the editor
ANNOTATIONS_LIBRARY = "annotations_library"


def get_flattened_id(parent_ids: Sequence[str], element_id: str) -> str:
    """
    Id in the compiled system of an element that is inside of subsystems or submodels, given from the outside to the inside.
    """
    return "_".join([*parent_ids, element_id])


# runpy.run_path is not thread safe, and the editor server uses several threads
_run_path_lock = threading.Lock()


def load_parameter_environment(pslk_path: str, system: Dict[str, Any]) -> Dict[str, Any]:
    """
    Variables defined by the initialization script of a model, that can be used on the properties of the blocks.
    """
    path = get_configuration_file(system, INITIALIZATION_SCRIPT, pslk_path)
    if path is None:
        return {}
    if not os.path.isfile(path) or not path.endswith(".py"):
        raise FileNotFoundError(f"Initialization script '{path}' not found or not a .py file.")
    try:
        with _run_path_lock:
            return runpy.run_path(path, init_globals={})
    except Exception as e:
        raise RuntimeError(f"Initialization script {path} load failed: {e}") from e


class Orientation(Enum):
    Horizontal = "Horizontal"
    Vertical = "Vertical"
    
    @classmethod
    def from_string(cls, value: str) -> "Orientation":
        if value == "Horizontal":
            return Orientation.Horizontal
        elif value == "Vertical":
            return Orientation.Vertical
        else:
            raise ValueError(f"Invalid orientation value: {value}")

class SegmentNode:
    def __init__(self, id: str, orientation: Orientation, xOrY: float, children: list["SegmentNode"]):
        self.id = id
        self.orientation = orientation
        self.xOrY = xOrY
        self.children = children

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SegmentNode":
        required = ("id", "orientation", "xOrY", "children")
        missing = [k for k in required if k not in data]
        if missing:
            raise ValueError(f"Missing fields in SegmentNode: {', '.join(missing)}")

        return cls(
            id=data["id"],
            orientation=Orientation.from_string(data["orientation"]),
            xOrY=float(data["xOrY"]),
            children=[cls.from_dict(c) for c in data.get("children", [])]
        )

    def to_dict(self):
        return {
            "id": self.id,
            "orientation": self.orientation.value,
            "xOrY": self.xOrY,
            "children": [c.to_dict() for c in self.children],
        }

class TargetNodeInfo:
    def __init__(self, target_id: str, port: int, x: float, y: float):
        self.target_id = target_id
        self.port = port
        self.x = x
        self.y = y

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TargetNodeInfo":
        required = ("targetId", "port", "x", "y")
        missing = [k for k in required if k not in data]
        if missing:
            raise ValueError(f"Missing fields in TargetNodeInfo: {', '.join(missing)}")

        return cls(
            target_id=data["targetId"],
            port=int(data["port"]),
            x=float(data["x"]),
            y=float(data["y"])
        )

    def to_dict(self):
        return {
            "targetId": self.target_id,
            "port": self.port,
            "x": self.x,
            "y": self.y,
        }
class LinkData:
    def __init__(
        self,
        id: str,
        source_id: str,
        source_port: int,
        source_x: float,
        source_y: float,
        segment_node: SegmentNode,
        target_nodes: Dict[str, TargetNodeInfo]
    ):
        self.id = id
        self.source_id = source_id
        self.source_port = source_port
        self.source_x = source_x
        self.source_y = source_y
        self.segment_node = segment_node
        self.target_nodes = target_nodes

    @classmethod
    def from_dict(cls, data: Dict[str, Any], parameter_env=None):
        required = [
            "id", "sourceId", "sourcePort",
            "sourceX", "sourceY",
            "segmentNode", "targetNodes"
        ]
        missing = [k for k in required if k not in data]
        if missing:
            raise ValueError(f"Missing fields in LinkData: {', '.join(missing)}")

        segment_root = SegmentNode.from_dict(data["segmentNode"])

        targets = {
            seg_id: TargetNodeInfo.from_dict(tgt)
            for seg_id, tgt in data["targetNodes"].items()
        }

        return cls(
            id=data["id"],
            source_id=data["sourceId"],
            source_port=int(data["sourcePort"]),
            source_x=float(data["sourceX"]),
            source_y=float(data["sourceY"]),
            segment_node=segment_root,
            target_nodes=targets,
        )

    def to_dict(self):
        return {
            "id": self.id,
            "sourceId": self.source_id,
            "sourcePort": self.source_port,
            "sourceX": self.source_x,
            "sourceY": self.source_y,
            "segmentNode": self.segment_node.to_dict(),
            "targetNodes": {k: v.to_dict() for k, v in self.target_nodes.items()},
        }


class SubsystemData:
    def __init__(
        self,
        id: str,
        label: str,
        input_ports: int,
        input_port_types: List[PortType],
        output_ports: int,
        output_port_types: List[PortType],
        json_data: HighLevelSystem,
        block_type: str = "subsystem",
    ):
        self.id = id
        self.label = label
        self.input_ports = input_ports
        self.input_port_types = input_port_types
        self.output_ports = output_ports
        self.output_port_types = output_port_types
        self.json_data = json_data
        self.block_type = block_type

    @property
    def description(self) -> str:
        return describe_block(self.label, self.block_type, self.id)

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        parameter_environment_namespace: Dict[str, Any],
        files: Tuple[str, ...] = (),
    ) -> "SubsystemData":
        # Required fields validation
        required_fields = [
            "id", "label", "inputPorts", "outputPorts", "inputPortTypes", "outputPortTypes",
            "jsonData"
        ]
        missing = [field for field in required_fields if field not in data]
        if missing:
            raise ValueError(f"Missing required fields in SubsystemData: {', '.join(missing)}, data type: {type(data)}, raw data: {json.dumps(data, indent=4)}")

        # Type and format checks
        try:
            block_id = str(data["id"])
            label = str(data["label"])
            input_ports = int(data["inputPorts"])
            input_port_types = [PortType.from_dict(data_i) for data_i in data["inputPortTypes"]]
            output_ports = int(data["outputPorts"])
            output_port_types = [PortType.from_dict(data_o) for data_o in data["outputPortTypes"]]
        except (TypeError, ValueError) as e:
            raise ValueError(f"Invalid type for one of the fields of the subsystem '{data['label']}' (id {data['id']}): {e}")

        raw_json_data = data["jsonData"]
        json_data = HighLevelSystem.from_dict(raw_json_data, parameter_environment_namespace, files)

        return cls(
            id=block_id,
            label=label,
            input_ports=input_ports,
            input_port_types=input_port_types,
            output_ports=output_ports,
            output_port_types=output_port_types,
            json_data=json_data,
        )

    @classmethod
    def from_submodel_block(
        cls,
        data: Dict[str, Any],
        parameter_environment_namespace: Dict[str, Any],
        files: Tuple[str, ...],
    ) -> "SubsystemData":
        """The submodel of a block, as a subsystem whose variables are its own ones"""
        label = str(data["label"])
        if not files:
            raise ValueError(f"The submodel {describe_block_data(data)} needs the path of the file where it is used")
        directory = os.path.dirname(files[-1])
        try:
            submodel = load_submodel_of_block(data, parameter_environment_namespace, directory)
            if submodel is None:
                raise ValueError("its file is not selected")
            real_path = os.path.realpath(submodel.path)
            if real_path in files:
                names = [os.path.basename(path) for path in (*files[files.index(real_path):], real_path)]
                raise ValueError(f"a submodel can not contain itself: {' > '.join(names)}")
            parameters = submodel.get_parameters(data.get("properties", {}), parameter_environment_namespace, directory)
            variables = submodel.get_variables(parameters, parameter_environment_namespace)
            json_data = HighLevelSystem.from_dict(submodel.system, variables, (*files, real_path))
        except Exception as e:
            raise ValueError(f"In the submodel {describe_block_data(data)}: {e}") from e

        def get_port_types(number: int) -> List[PortType]:
            return [PortType(port_category=PortCategory.inherited) for _ in range(number)]

        return cls(
            id=str(data["id"]),
            label=label,
            input_ports=len(submodel.input_labels),
            input_port_types=get_port_types(len(submodel.input_labels)),
            output_ports=len(submodel.output_labels),
            output_port_types=get_port_types(len(submodel.output_labels)),
            json_data=json_data,
            block_type=str(data["blockType"]),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "inputPorts": self.input_ports,
            "inputPortTypes": self.input_port_types,
            "outputPorts": self.output_ports,
            "outputPortTypes": self.output_port_types,
            "blockLibrary": self.block_library,
            "blockType": self.block_type,
            "properties": self.properties,
        }

class HighLevelSystem:
    def __init__(
        self,
        simulation_configuration: str,
        initialization_python_script_path: str,
        toolkit_configuration_path: str,
        blocks: Optional[List[HighLevelBlock]],
        links: Optional[List[LinkData]],
        subsystems: Optional[List[SubsystemData]]
    ):
        self.simulation_configuration = simulation_configuration
        self.initialization_python_script_path = initialization_python_script_path
        self.toolkit_configuration_path = toolkit_configuration_path
        self.blocks = blocks
        self.links = links
        self.subsystems = subsystems

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        parameter_environment_namespace: Dict[str, Any],
        files: Tuple[str, ...] = (),
    ) -> "HighLevelSystem":
        """
        Args:
            files: Real path of the model, followed by the ones of the submodels where this system is, if any.
        """
        required = [
            "blocks",
            "links",
            "subsystems"
        ]
        missing = [f for f in required if f not in data]
        if missing:
            raise ValueError(f"Missing fields in HighLevelSystem: {', '.join(missing)}, raw json: {data}")
        # parse blocks
        raw_blocks = data["blocks"]
        if raw_blocks is not None:
            raw_blocks = [b for b in raw_blocks if b.get("blockLibrary") != ANNOTATIONS_LIBRARY]
        raw_submodel_blocks = [b for b in raw_blocks or [] if is_submodel_block(b)]
        blocks = (
            [HighLevelBlock.from_dict(b, parameter_environment_namespace) for b in raw_blocks if not is_submodel_block(b)]
            if raw_blocks is not None
            else None
        )
        if len(files) > 1:
            for block in blocks or []:
                block.is_in_submodel = True
                make_block_paths_absolute(block.properties, os.path.dirname(files[-1]))

        # parse links
        raw_links = data["links"]
        links = (
            [LinkData.from_dict(l, parameter_environment_namespace) for l in raw_links]
            if raw_links is not None
            else None
        )

        raw_subsystems = data["subsystems"]
        subsystems = (
            [SubsystemData.from_dict(s, parameter_environment_namespace, files) for s in raw_subsystems]
            if raw_subsystems is not None
            else None
        )
        if raw_submodel_blocks:
            subsystems = (subsystems or []) + [
                SubsystemData.from_submodel_block(b, parameter_environment_namespace, files) for b in raw_submodel_blocks
            ]

        return cls(
            simulation_configuration=data.get("simulation_configuration", ""),
            initialization_python_script_path=data.get("initialization_python_script_path", ""),
            toolkit_configuration_path=data.get("toolkit_configuration_path", ""),
            blocks=blocks,
            links=links,
            subsystems=subsystems)
        
    @classmethod
    def from_dict_file(
        cls,
        reference_path_or_file: str,
        data: Dict[str, Any],
    ) -> Tuple["HighLevelSystem", Dict[str, Any]]:
        required = [
            "blocks",
            "links",
            "subsystems"
        ]
        missing = [f for f in required if f not in data]
        if missing:
            raise ValueError(f"Missing fields in HighLevelSystem: {', '.join(missing)}, data type: {type(data)}, raw data: {json.dumps(data, indent=4)}")

        parameter_environment_namespace = load_parameter_environment(reference_path_or_file, data)
        files = (os.path.realpath(reference_path_or_file),)
        return (HighLevelSystem.from_dict(data, parameter_environment_namespace, files), parameter_environment_namespace)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "simulation_configuration": self.simulation_configuration,
            "initialization_python_script_path": self.initialization_python_script_path,
            "toolkit_configuration_path": self.toolkit_configuration_path,
            "blocks": [b.to_dict() for b in self.blocks] if self.blocks is not None else None,
            "links": [l.to_dict() for l in self.links] if self.links is not None else None,
            "subsystems": [s.to_dict() for s in self.subsystems] if self.subsystems is not None else None
        }


    def _prefix_ids(self, prefix: str):

        def rename(id: str) -> str:
            return get_flattened_id([prefix], id)

        for block in self.blocks:
            block.id = rename(block.id)

        for link in self.links:
            link.id = rename(link.id)
            link.source_id = rename(link.source_id)

            for target in link.target_nodes.values():
                target.target_id = rename(target.target_id)

            link.target_nodes = {
                rename(segment_id): target
                    for segment_id, target in link.target_nodes.items()
            }

            def visit(node: SegmentNode):
                node.id = rename(node.id)
                for child in node.children:
                    visit(child)

            visit(link.segment_node)

    def _inline_subsystem(self, subsystem: SubsystemData):

        inner = subsystem.json_data

        # Prefix all ids
        inner._prefix_ids(subsystem.id)

        # --------------------------------------------------------
        # Build lookup tables
        # --------------------------------------------------------

        incoming_links: Dict[Tuple[str, int], List[LinkData]] = {}   # (target_id, port) -> [LinkData]

        for link in self.links:

            for target in link.target_nodes.values():
                incoming_links.setdefault(
                    (target.target_id, target.port), []
                ).append(link)

        # --------------------------------------------------------
        # Find subsystem interface blocks
        # --------------------------------------------------------

        input_blocks = {}
        output_blocks = {}

        for block in inner.blocks:

            if block.block_library != SUBMODEL_LIBRARY:
                continue

            port = int(block.properties["PortIndex"]["value"])

            if block.block_type == "input_port":
                input_blocks[port] = block

            elif block.block_type == "output_port":
                output_blocks[port] = block

        # --------------------------------------------------------
        # INPUTS
        # --------------------------------------------------------

        inner_links_to_delete = []
        # Source of the ports: from the output of an input_port, or of the subsystem, to the one that it is connected to
        sources: Dict[Tuple[str, int], Tuple[str, int]] = {}

        for port, input_block in input_blocks.items():

            outer_links = incoming_links.get((subsystem.id, port), [])

            if len(outer_links) != 1:
                raise ValueError(
                    f"Input '{input_block.label}' ({port}) of block {subsystem.description} must have exactly one incoming link."
                )

            outer = outer_links[0]

            # link leaving input_port
            produced = [
                l for l in inner.links
                if l.source_id == input_block.id
            ]

            if len(produced) == 0:
                raise ValueError(
                    f"The block {input_block.description} inside of {subsystem.description} must have one outgoing link."
                )

            # append every internal destination. There are several links if other subsystem inside has an input connected to an output
            for inner_link in produced:
                outer.target_nodes.update(inner_link.target_nodes)
                inner_links_to_delete.append(inner_link)

            sources[(input_block.id, 0)] = (outer.source_id, outer.source_port)

        # --------------------------------------------------------
        # OUTPUTS
        # --------------------------------------------------------

        for port, output_block in output_blocks.items():

            producer = [
                l for l in inner.links
                if any(
                    t.target_id == output_block.id
                    for t in l.target_nodes.values()
                )
            ]

            if len(producer) != 1:
                raise ValueError(
                    f"The block {output_block.description} inside of {subsystem.description} must have one incoming link."
                )

            producer = producer[0]
            sources[(subsystem.id, port)] = (producer.source_id, producer.source_port)

            producer.target_nodes = {
                seg_id: target
                for seg_id, target in producer.target_nodes.items()
                if target.target_id != output_block.id
            }

            if len(producer.target_nodes) == 0:
                inner_links_to_delete.append(producer)

        # An output can come directly from an input, and this one from other output of the same subsystem
        for link in self.links:
            source = (link.source_id, link.source_port)
            visited = set()
            while source in sources:
                if source in visited:
                    raise ValueError(f"The signal of the output {link.source_port} of block {subsystem.description} is a loop without any source")
                visited.add(source)
                source = sources[source]
            link.source_id, link.source_port = source

        # Remove interface links
        inner.links = [
            l for l in inner.links
            if l not in inner_links_to_delete
        ]

        # Remove interface blocks
        inner.blocks = [
            b for b in inner.blocks
            if not (
                b.block_library == SUBMODEL_LIBRARY
                and b.block_type in ("input_port", "output_port")
            )
        ]

        # Merge
        self.blocks.extend(inner.blocks)
        self.links.extend(inner.links)
        
    def _connect_goto_blocks(self):
        """
        Replace the goto and from blocks with links from the source of each goto. The tags are only for this system, and
        not for its subsystems.
        """
        routing_blocks = {block.id: block for block in self.blocks or [] if block.block_library == ROUTING_LIBRARY}
        if not routing_blocks:
            return
        links = self.links or []

        def get_tag(block: HighLevelBlock) -> str:
            return str(block.properties["Tag"]["value"])

        incoming_links = {target.target_id: link for link in links for target in link.target_nodes.values()}
        gotos: Dict[str, HighLevelBlock] = {}
        for block in routing_blocks.values():
            if block.block_type != "goto":
                continue
            other = gotos.setdefault(get_tag(block), block)
            if other is not block:
                raise ValueError(f"The blocks {other.description} and {block.description} have the same tag '{get_tag(block)}'")
            if block.id not in incoming_links:
                raise ValueError(f"The block {block.description}, with the tag '{get_tag(block)}', has nothing connected")

        def get_source_link(from_block: HighLevelBlock) -> LinkData:
            block, visited = from_block, set()
            while True:
                tag = get_tag(block)
                if tag not in gotos:
                    raise ValueError(f"The block {block.description} needs a goto block with the tag '{tag}' in the same system")
                if tag in visited:
                    raise ValueError(
                        f"The signal of the block {from_block.description} has no source, as its goto and from blocks make a loop"
                    )
                visited.add(tag)
                link = incoming_links[gotos[tag].id]
                if link.source_id not in routing_blocks:
                    return link
                # The goto is connected to another from
                block = routing_blocks[link.source_id]

        source_links = {
            block.id: get_source_link(block) for block in routing_blocks.values() if block.block_type == "from"
        }
        # The targets are added to the same link, as the ports of the subsystems can only have one
        for link in links:
            if link.source_id in source_links:
                source_links[link.source_id].target_nodes.update(link.target_nodes)
        self.links = [link for link in links if link.source_id not in source_links]
        for link in self.links:
            link.target_nodes = {
                segment_id: target for segment_id, target in link.target_nodes.items()
                if target.target_id not in routing_blocks
            }
        self.blocks = [block for block in self.blocks if block.id not in routing_blocks]

    def flatten_subsystems(self):
        # Before the subsystems, so that each one has its own tags
        self._connect_goto_blocks()

        if not self.subsystems:
            return

        if self.blocks is None:
            self.blocks = []

        if self.links is None:
            self.links = []

        for subsystem in self.subsystems:
            subsystem.json_data.flatten_subsystems()

            self._inline_subsystem(subsystem)

        self.subsystems = []

        links_to_remove = []

        # Cleanup dangling links
        for link in self.links:
            if link.source_id not in [b.id for b in self.blocks]:
                links_to_remove.append(link)

            target_nodes_to_delete = []
            for key, target_node in link.target_nodes.items():
                if target_node.target_id not in [b.id for b in self.blocks]:
                    target_nodes_to_delete.append(key)

            for key in target_nodes_to_delete:
                del link.target_nodes[key]

        self.links = [
            l for l in self.links
            if l not in links_to_remove
        ]
                    
            
    def propagate_and_validate_port_types(self) -> None:
        """
        Resolve inherited port types by propagating through links and inheritance groups.
        Modifies block port types in-place.

        Assumptions:
            self.blocks -> list[HighLevelBlock]
            self.links  -> list[LinkData]

            Each block has:
                block.id
                block.input_port_types   -> list[PortType]
                block.output_port_types  -> list[PortType]

        Raises:
            ValueError on unresolved types or incompatible connections.
        """

        if self.blocks is None:
            return

        if self.links is None:
            self.links = []

        # ---------------------------------------------------------
        # Helpers
        # ---------------------------------------------------------

        block_map = {b.id: b for b in self.blocks}

        def is_inherited(pt):
            return pt.port_category == PortCategory.inherited

        def is_known(pt):
            return not is_inherited(pt)

        def clone_type(pt):
            return PortType(
                port_category=pt.port_category,
                signal_value_type=pt.signal_value_type,
                enumeration_name=pt.enumeration_name,
                structure_name=pt.structure_name,
                pointing_object_class_name=pt.pointing_object_class_name,
                other_type_name=pt.other_type_name,
                supported_port_types_for_inheritance=pt.supported_port_types_for_inheritance,
                inheritance_group=pt.inheritance_group,
            )

        def same_type(a: PortType, b: PortType) -> bool:
            return (
                a.port_category == b.port_category
                and a.signal_value_type == b.signal_value_type
                and a.enumeration_name == b.enumeration_name
                and a.structure_name == b.structure_name
                and a.pointing_object_class_name == b.pointing_object_class_name
                and a.other_type_name == b.other_type_name
            )
        
        def is_allowed_inheritance(dst: PortType, src: PortType) -> bool:
            """
            Can dst inherit src?
            """

            # no restriction → always allowed
            if not dst.supported_port_types_for_inheritance:
                return True

            # must match at least one allowed template
            for allowed in dst.supported_port_types_for_inheritance:
                ports_log.debug("Checking if %s can be inherited for %s against allowed template %s", src, dst, allowed)
                if allowed == "FullySupportedSignalValueType.Any":
                    if src.port_category == PortCategory.fully_supported_signal_value:
                        return True
                else:
                    if same_type(allowed, src):
                        return True

            return False

        def assign(dst, src, context):
            """
            Copy concrete type src into inherited dst.
            Returns True if changed.
            """
            if is_known(dst):
                return False

            if is_inherited(src):
                return False
            
            if not is_allowed_inheritance(dst, src):
                raise ValueError(
                    f"Incompatible port types: {src.to_string()} is not one of the types that can be inherited, "
                    f"{dst.to_string()}. {context}"
                )

            dst.port_category = src.port_category
            dst.signal_value_type = src.signal_value_type
            dst.enumeration_name = src.enumeration_name
            dst.structure_name = src.structure_name
            dst.pointing_object_class_name = src.pointing_object_class_name
            dst.other_type_name = src.other_type_name
            dst.supported_port_types_for_inheritance = (
                src.supported_port_types_for_inheritance
            )

            return True

        def unify(a, b, context):
            """
            Make a and b compatible.
            Returns True if something changed.
            """
            # both known
            if is_known(a) and is_known(b):
                if not same_type(a, b):
                    raise ValueError(
                        f"Incompatible port types: {a.to_string()} and {b.to_string()}. {context}"
                    )
                return False

            # a known, b inherited
            if is_known(a) and is_inherited(b):
                return assign(b, a, context)

            # b known, a inherited
            if is_known(b) and is_inherited(a):
                return assign(a, b, context)

            # both inherited
            return False

        # ---------------------------------------------------------
        # Iterative propagation
        # ---------------------------------------------------------

        changed = True

        while changed:
            changed = False

            # -------------------------------------------------
            # Pass A: propagate through links
            # -------------------------------------------------
            for link in self.links:
                if link.source_id not in block_map:
                    raise ValueError(
                        f"Link source block '{link.source_id}' not found"
                    )

                src_block = block_map[link.source_id]

                if link.source_port >= len(src_block.output_port_types):
                    raise ValueError(
                        f"Invalid source port {link.source_port} "
                        f"on block {src_block.description}"
                    )

                src_type = src_block.output_port_types[link.source_port]

                for target in link.target_nodes.values():
                    if target.target_id not in block_map:
                        raise ValueError(
                            f"Link target block '{target.target_id}' not found"
                        )

                    tgt_block = block_map[target.target_id]

                    if target.port >= len(tgt_block.input_port_types):
                        raise ValueError(
                            f"Invalid target port {target.port} "
                            f"on block {tgt_block.description}"
                        )

                    tgt_type = tgt_block.input_port_types[target.port]

                    changed |= unify(
                        src_type,
                        tgt_type,
                        context=(
                            f"In the link from the output port {link.source_port} of block {src_block.description} "
                            f"to the input port {target.port} of block {tgt_block.description}"
                        ),
                    )

            # -------------------------------------------------
            # Pass B: propagate inside each block by inheritance group
            # -------------------------------------------------
            for block in self.blocks:

                groups = {}

                # inputs
                for i, pt in enumerate(block.input_port_types):
                    g = pt.inheritance_group
                    if g not in groups:
                        groups[g] = []
                    groups[g].append(("input", i, pt))

                # outputs
                for i, pt in enumerate(block.output_port_types):
                    g = pt.inheritance_group
                    if g not in groups:
                        groups[g] = []
                    groups[g].append(("output", i, pt))

                # unify all ports inside each group
                for group_id, ports in groups.items():
                    known = None

                    for _, _, pt in ports:
                        if is_known(pt):
                            if known is None:
                                known = pt
                            else:
                                if not same_type(known, pt):
                                    raise ValueError(
                                        f"The ports of block {block.description} must have the same type, "
                                        f"but they are {known.to_string()} and {pt.to_string()}"
                                    )

                    if known is not None:
                        for _, _, pt in ports:
                            changed |= unify(
                                known,
                                pt,
                                context=(
                                    f"In the ports of block {block.description}"
                                ),
                            )

        # ---------------------------------------------------------
        # Final unresolved check
        # ---------------------------------------------------------
        connected_inputs = {
            (target.target_id, target.port) for link in self.links for target in link.target_nodes.values()
        }
        unresolved_ports = [
            (block, direction, i)
            for block in self.blocks
            for direction, port_types in (("input", block.input_port_types), ("output", block.output_port_types))
            for i, pt in enumerate(port_types)
            if is_inherited(pt)
        ]
        for block, direction, i in unresolved_ports:
            # The ports that depend on it are not the ones to fix
            if direction == "input" and (block.id, i) not in connected_inputs:
                raise ValueError(
                    f"The input port {i} of block {block.description} has nothing connected, so its type is not known"
                )
        for block, direction, i in unresolved_ports:
            raise ValueError(f"The type of the {direction} port {i} of block {block.description} is not known")