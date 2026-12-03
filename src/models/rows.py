from typing import Any, List

from src.core.money import parse_balance


def cell(values: List[Any], index: int) -> Any:
    """
    Reads one cell from a raw table row.
    Input: the row as returned by Graph and a column index.
    Output: the cell value, or None when the row is shorter than the index.
    """
    return values[index] if len(values) > index else None


def text(value: Any) -> str:
    """
    Normalizes a raw cell to stripped text.
    Input: any cell value.
    Output: the stripped string, or "" when the cell is empty.
    """
    if value is None:
        return ""
    return str(value).strip()


def money(value: Any) -> float:
    """
    Reads a raw cell as money.
    Input: any cell value, including numeric strings from text-formatted cells.
    Output: the parsed amount, or 0.0 when the cell cannot be parsed.
    """
    parsed = parse_balance(value)
    return 0.0 if parsed is None else parsed
