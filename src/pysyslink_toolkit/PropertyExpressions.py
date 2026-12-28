"""
Evaluation of the expressions written as the value of the block properties.
"""
import math
import re
from typing import Any, Dict

import numpy as np

from pysyslink_toolkit.logs import get_logger

log = get_logger("render")

_LITERAL_STRING_PROPERTY_TYPES = {
    "string",
    "code",
    "multiline",
    "expression",
    "enum",
    "file",
    "directory",
    "color",
    "json",
}
# In the rest of the literals, like the code, ${...} can be part of the text
_TEXT_EXPRESSION_PROPERTY_TYPES = {"string", "enum", "file", "directory", "color"}
_PATH_PROPERTY_TYPES = {"file", "directory"}
_NUMBER_TYPES = {"int", "float", "double"}
# $${ is the text ${, instead of the start of an expression
_TEXT_EXPRESSION = re.compile(r"\$\$\{|\$\{([^{}]*)\}")

# Available on every expression. The variables of the initialization script with the same name take precedence.
_DEFAULT_NAMES: Dict[str, Any] = {
    "np": np,
    "math": math,
    "pi": math.pi,
    "inf": math.inf,
    "nan": math.nan,
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "asin": np.arcsin,
    "acos": np.arccos,
    "atan": np.arctan,
    "atan2": np.arctan2,
    "sinh": np.sinh,
    "cosh": np.cosh,
    "tanh": np.tanh,
    "sqrt": np.sqrt,
    "exp": np.exp,
    "log": np.log,
    "log10": np.log10,
    "floor": np.floor,
    "ceil": np.ceil,
}


class UnevaluatedExpression(str):
    """
    An expression that could not be evaluated, for example because a variable is not defined yet. It is only used to draw
    the blocks, and it can only be shown as a text, as nothing is known about its value.
    """
    def __repr__(self) -> str:
        return str(self)  # Without quotes in the text of an array


def _is_literal(property_type: str) -> bool:
    return property_type in _LITERAL_STRING_PROPERTY_TYPES or property_type.startswith(("enum(", "options("))


def _accepts_text_expressions(property_type: str) -> bool:
    return property_type in _TEXT_EXPRESSION_PROPERTY_TYPES or property_type.startswith(("enum(", "options("))


def is_path(property_type: str) -> bool:
    """If the value is a path or a list of them"""
    return (_get_element_type(property_type) or property_type) in _PATH_PROPERTY_TYPES


def has_text_expression(text: str) -> bool:
    return "${" in text


def _get_element_type(property_type: str) -> str | None:
    """Type of the elements of an array, vector or matrix, or None if the property is not one of them."""
    if property_type.endswith("[]"):
        return property_type[:-2]
    collection = re.fullmatch(r"(?:vector|matrix)(?:<(.+)>)?", property_type)
    return (collection.group(1) or "double") if collection else None


def _has_expressions(element_type: str) -> bool:
    # DataType, InputDataType... are the names of other properties, that have the actual type
    return (
        element_type in _NUMBER_TYPES | {"bool", "complex_double"}
        or element_type.endswith("DataType")
        or element_type.startswith("matrix<")
    )


def _evaluate(expression: str, property_type: str, names: Dict[str, Any]) -> Any:
    expression = expression.strip()
    if property_type == "bool" and expression.lower() in {"true", "false"}:
        return expression.lower() == "true"
    value = eval(expression, names)
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value.item() if isinstance(value, np.generic) else value


def _evaluate_elements(value: Any, element_type: str, names: Dict[str, Any]) -> Any:
    if isinstance(value, (list, tuple)):
        return [_evaluate_elements(element, element_type, names) for element in value]
    if not isinstance(value, str):
        return value
    try:
        return _evaluate(value, element_type, names)
    except Exception as e:
        raise ValueError(f"'{value}': {e}") from e


def _evaluate_text(value: Any, names: Dict[str, Any]) -> Any:
    """A text is written as it is, so its expressions have to be inside of ${}"""
    if isinstance(value, (list, tuple)):
        return [_evaluate_text(element, names) for element in value]
    if not isinstance(value, str):
        return value

    def evaluate(match: re.Match) -> str:
        expression = match.group(1)
        if expression is None:
            return "${"
        try:
            return str(_evaluate(expression, "string", names))
        except Exception as e:
            raise ValueError(f"'${{{expression}}}': {e}") from e

    return _TEXT_EXPRESSION.sub(evaluate, value)


def _check_options(value: Any, options: Any) -> None:
    """The editor only offers the options, but it does not know the result of the expressions."""
    names = [option.get("value") if isinstance(option, dict) else option for option in options or []]
    for element in value if isinstance(value, list) else [value]:
        if names and element not in names:
            raise ValueError(f"the result must be one of {', '.join(map(str, names))}, but it is {element!r}")


def _check_numbers(value: Any, number_type: str, limits: Dict[str, Any]) -> Any:
    """The editor does the same checks for the numbers, but it does not know the result of the expressions."""
    if isinstance(value, (list, tuple)):
        return [_check_numbers(element, number_type, limits) for element in value]
    if isinstance(value, np.ndarray):
        return _check_numbers(value.tolist(), number_type, limits)
    if not isinstance(value, (int, float, np.number)) or isinstance(value, np.complexfloating):
        raise ValueError(f"the result must be a number, but it is {value!r}")
    if number_type == "int":
        if value != value or value in (math.inf, -math.inf) or int(value) != value:
            raise ValueError(f"the result must be an integer, but it is {value}")
        value = int(value)
    if limits.get("min") is not None and value < limits["min"]:
        raise ValueError(f"the result must be at least {limits['min']}, but it is {value}")
    if limits.get("max") is not None and value > limits["max"]:
        raise ValueError(f"the result must be at most {limits['max']}, but it is {value}")
    return value


def _contains_text(value: Any) -> bool:
    return isinstance(value, str) or (isinstance(value, (list, tuple)) and any(_contains_text(v) for v in value))


def evaluate_property(entry: Dict[str, Any], variables: Dict[str, Any]) -> Any:
    """
    Value of a property, after evaluating its expressions with the variables of the initialization script.

    The whole value can be an expression, and also each one of the elements of the numeric arrays and matrices.
    In the texts, enumerations and paths, the expressions are inside of ${}.
    """
    value = entry["value"]
    property_type = entry["type"]
    element_type = _get_element_type(property_type)
    if not _contains_text(value):
        return value

    names = {**_DEFAULT_NAMES, **variables}
    if _accepts_text_expressions(element_type or property_type):
        result = _evaluate_text(value, names)
        if result != value and (element_type or property_type) == "enum":
            _check_options(result, entry.get("options") or (entry.get("metadata") or {}).get("options"))
        return result
    if _is_literal(property_type):
        return value
    if isinstance(value, str):
        value = _evaluate(value, property_type, names)
    if element_type is not None and _has_expressions(element_type):
        value = _evaluate_elements(value, element_type, names)

    number_type = element_type or property_type
    if number_type in _NUMBER_TYPES:
        if element_type is None and isinstance(value, (list, tuple)):
            raise ValueError(f"the result must be a number, but it is {value!r}")
        metadata = entry.get("metadata") or {}
        value = _check_numbers(value, number_type, {
            limit: entry.get(limit, metadata.get(limit)) for limit in ("min", "max")
        })
    return value


def _mark_as_unevaluated(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return [_mark_as_unevaluated(element) for element in value]
    return UnevaluatedExpression(value) if isinstance(value, str) else value


def evaluate_property_to_draw(entry: Dict[str, Any], variables: Dict[str, Any]) -> Any:
    """Like evaluate_property, but the value has its expressions as they are written if there is an error"""
    try:
        return evaluate_property(entry, variables)
    except Exception as e:
        log.debug("Showing %r without evaluating it: %s", entry["value"], e)
        return _mark_as_unevaluated(entry["value"])


def has_unevaluated_expressions(value: Any) -> bool:
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        return any(has_unevaluated_expressions(element) for element in value)
    return isinstance(value, UnevaluatedExpression)
