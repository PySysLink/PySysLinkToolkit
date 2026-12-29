from dataclasses import dataclass
from typing import List


@dataclass
class ToolkitConfig:
    # Folders where the plugins are searched
    plugin_paths: List[str]
    # Organization of the block palette, the default one of the toolkit is used if not given
    block_palette_path: str | None = None
