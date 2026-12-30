"""Names of the signals that arrive to a block, to show them to the user."""
from dataclasses import dataclass
from typing import Any, Dict, List, Sequence

from pysyslink_toolkit.HighLevelSystem import ROUTING_LIBRARY


@dataclass(frozen=True)
class SignalName:
    text: str
    # If the user has written it, on the link
    is_from_link: bool = False


def _find_system(system: Dict[str, Any], parent_ids: Sequence[str]) -> Dict[str, Any]:
    for parent_id in parent_ids:
        subsystem = next((s for s in system.get("subsystems") or [] if s["id"] == parent_id), None)
        if subsystem is None:
            return {}
        system = subsystem["jsonData"]
    return system


def _get_name(system: Dict[str, Any], link: Dict[str, Any]) -> SignalName | None:
    if link.get("name"):
        return SignalName(link["name"], is_from_link=True)
    elements = [*(system.get("blocks") or []), *(system.get("subsystems") or [])]
    source = next((element for element in elements if element["id"] == link["sourceId"]), None)
    if source is None:
        return None
    if source.get("blockLibrary") == ROUTING_LIBRARY:
        return SignalName(str(source["properties"]["Tag"]["value"]))
    if source["outputPorts"] <= 1:
        return SignalName(source["label"])
    information = source.get("blockRenderInformation") or source.get("subsystemRenderInformation") or {}
    labels = information.get("output_port_labels") or []
    port = link["sourcePort"]
    label = labels[port] if port < len(labels) else None
    return SignalName(f"{source['label']} {label or port + 1}")


def get_input_signal_names(
    system: Dict[str, Any], parent_ids: Sequence[str], block_id: str, input_ports: int
) -> List[SignalName | None]:
    """
    The name of the link of each input. Without it, the tag if it comes from a from block, or the name of the block where it
    comes from. The inputs without a link have None.

    system is the content of the file where the block is, and parent_ids the subsystems of that file where it is.
    """
    system = _find_system(system, parent_ids)
    names: List[SignalName | None] = [None] * input_ports
    for link in system.get("links") or []:
        for target in link["targetNodes"].values():
            if target["targetId"] == block_id and 0 <= target["port"] < input_ports:
                names[target["port"]] = _get_name(system, link)
    return names
