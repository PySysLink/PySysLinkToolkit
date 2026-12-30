"""The colors of the plots."""
import threading
from contextlib import contextmanager

import matplotlib
import matplotlib.style
from cycler import cycler

_BACKGROUND = "#1f1f1f"
_FOREGROUND = "#d4d4d4"

_DARK_STYLE = {
    name: {"black": _BACKGROUND, "white": _FOREGROUND}.get(value, value) if isinstance(value, str) else value
    for name, value in matplotlib.style.library["dark_background"].items()
}
_DARK_STYLE.update({
    "grid.color": "#555555",
    "legend.edgecolor": "#555555",
    # The default colors of matplotlib, but lighter, so that each signal has the same one in both themes
    "axes.prop_cycle": cycler(color=[
        "#4da3e0", "#ff9f43", "#4fc264", "#f0655f", "#b18ae0", "#c08a7d", "#ee95d3", "#a6a6a6", "#cfd04a", "#3fd0e0",
    ]),
})

# The style of matplotlib is the same for all the threads
_drawing = threading.Lock()


def get_plot_theme(option: str, editor_theme: str) -> str:
    """Returns "light" or "dark", for the value of the property of a scope"""
    return editor_theme if option == "auto" else option


def get_style(plot_theme: str) -> dict:
    """The light one is the default of matplotlib, or what the user has configured"""
    return _DARK_STYLE if plot_theme == "dark" else {}


@contextmanager
def plot_style(plot_theme: str):
    with _drawing, matplotlib.rc_context(get_style(plot_theme)):
        yield
