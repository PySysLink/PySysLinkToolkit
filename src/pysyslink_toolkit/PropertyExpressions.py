"""
Evaluation of the expressions written as the value of the block properties.
"""
import math
import re
from typing import Any, Dict

import numpy as np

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
_NUMBER_TYPES = {"int", "float", "double"}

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


def _is_literal(property_type: str) -> bool:
    return property_type in _LITERAL_STRING_PROPERTY_TYPES or property_type.startswith(("enum(", "options("))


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
    """
    value = entry["value"]
    property_type = entry["type"]
    element_type = _get_element_type(property_type)
    if not _contains_text(value) or _is_literal(property_type):
        return value

    names = {**_DEFAULT_NAMES, **variables}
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
