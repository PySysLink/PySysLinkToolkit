"""Conversion of matplotlib figures to HTML."""
import html
import io
import uuid

import matplotlib
import mpld3
from matplotlib.colors import to_hex, to_rgba


def figure_to_html(figure, plot_format: str) -> str:
    if plot_format == "static":
        return _static_html(figure)

    # mpld3 draws these as if they were normal axes, without an error
    projections = {axes.name for axes in figure.axes} - {"rectilinear"}
    if projections:
        reason = f"{', '.join(sorted(projections))} axes are not supported"
    else:
        try:
            figure_id = f"fig_el{uuid.uuid4().hex}"
            return _interactive_colors(figure, figure_id) + mpld3.fig_to_html(figure, figid=figure_id)
        except Exception as error:
            reason = f"{type(error).__name__}: {error}"
    return (
        '<p style="font-family: sans-serif; font-size: 12px">'
        f"Shown as a static plot, it cannot be interactive ({html.escape(reason)}).</p>"
        + _static_html(figure)
    )


def _interactive_colors(figure, figure_id: str) -> str:
    # mpld3 always draws the axes, the grid and the buttons in black, and does not draw the background of the figure
    style = matplotlib.rcParams
    rules = (
        f"#{figure_id} :is(.mpld3-xaxis, .mpld3-yaxis) :is(line, path) {{ stroke: {to_hex(style['axes.edgecolor'])} !important; }}"
        f"#{figure_id} :is(.mpld3-xaxis, .mpld3-yaxis) text {{ fill: {to_hex(style['xtick.color'])} !important; }}"
        f"#{figure_id} :is(.mpld3-xgrid, .mpld3-ygrid) line {{ stroke: inherit; }}"
    )
    background = figure.get_facecolor()
    if to_rgba(background)[3] > 0:
        rules += f"#{figure_id}, #{figure_id} svg {{ background-color: {to_hex(background)} !important; }}"
        if sum(to_rgba(background)[:3]) < 1.5:
            rules += f"#{figure_id} .mpld3-toolbar image {{ filter: invert(1); }}"
    return f"<style>{rules}</style>"


def _static_html(figure) -> str:
    output = io.StringIO()
    figure.savefig(output, format="svg")
    svg = output.getvalue()
    # Without the XML header, which is not valid inside HTML
    return svg[svg.index("<svg"):].replace("<svg", '<svg style="max-width: 100%; height: auto"', 1)
