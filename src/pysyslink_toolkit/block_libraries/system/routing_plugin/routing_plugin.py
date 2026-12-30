import pysyslink_toolkit
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlockStructure


class RoutingPlugin(pysyslink_toolkit.BlockLibraryPlugin):
    def _compile_block(self, high_level_block: HighLevelBlock, pslk_path: str) -> LowLevelBlockStructure:
        # HighLevelSystem replaces the goto and from blocks with links before the blocks are compiled
        raise RuntimeError("The goto and from blocks can not be compiled by themselves")
