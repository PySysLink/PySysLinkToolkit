import pysyslink_toolkit
from pysyslink_toolkit.BlockRenderInformation import BlockRenderInformation
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlockStructure


class AnnotationsPlugin(pysyslink_toolkit.BlockLibraryPlugin):
    def _compile_block(self, high_level_block: HighLevelBlock, pslk_path: str) -> LowLevelBlockStructure:
        # HighLevelSystem discards the notes before the blocks are compiled
        raise RuntimeError("The notes can not be compiled")

    def _get_block_render_information(self, high_level_block: HighLevelBlock, pslk_path: str) -> BlockRenderInformation:
        render_information = super()._get_block_render_information(high_level_block, pslk_path)
        # They can have much more text than a block
        render_information.max_width = 1200.0
        render_information.max_height = 1200.0
        return render_information
