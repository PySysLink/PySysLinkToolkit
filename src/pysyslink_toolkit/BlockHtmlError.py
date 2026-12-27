class BlockHtmlError(Exception):
    """The HTML of a block cannot be created because of something that the user has to fix.

    The message is shown to the user as it is, without a traceback.
    """
