"""Conversion of matplotlib figures to HTML."""
import html
import io

import mpld3


def figure_to_html(figure, plot_format: str) -> str:
    if plot_format == "static":
        return _static_html(figure)

    # mpld3 draws these as if they were normal axes, without an error
    projections = {axes.name for axes in figure.axes} - {"rectilinear"}
    if projections:
        reason = f"{', '.join(sorted(projections))} axes are not supported"
    else:
        try:
            return mpld3.fig_to_html(figure)
        except Exception as error:
            reason = f"{type(error).__name__}: {error}"
    return (
        '<p style="font-family: sans-serif; font-size: 12px">'
        f"Shown as a static plot, it cannot be interactive ({html.escape(reason)}).</p>"
        + _static_html(figure)
    )


def _static_html(figure) -> str:
    output = io.StringIO()
    figure.savefig(output, format="svg")
    svg = output.getvalue()
    # Without the XML header, which is not valid inside HTML
    return svg[svg.index("<svg"):].replace("<svg", '<svg style="max-width: 100%; height: auto"', 1)
