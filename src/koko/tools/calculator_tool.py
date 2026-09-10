"""
koko.tools.calculator_tool
===========================
High-speed local calculator and unit/date conversion tool for KokoAssistant.
Resolves mathematical expressions, percentages, unit conversions and date calculations
locally in under 1ms without requiring external LLM calls.
"""

import ast
import logging
import math
import operator
import re
from datetime import datetime, date, timedelta
from typing import Any, Dict, Optional

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

_SAFE_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_SAFE_FUNCTIONS = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "pi": math.pi,
    "e": math.e,
}


def _eval_node(node):
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError("Unsupported constant")
    elif isinstance(node, ast.BinOp):
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        op_type = type(node.op)
        if op_type in _SAFE_OPERATORS:
            return _SAFE_OPERATORS[op_type](left, right)
        raise ValueError(f"Unsupported binary operator: {op_type}")
    elif isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand)
        op_type = type(node.op)
        if op_type in _SAFE_OPERATORS:
            return _SAFE_OPERATORS[op_type](operand)
        raise ValueError(f"Unsupported unary operator: {op_type}")
    elif isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCTIONS:
            args = [_eval_node(arg) for arg in node.args]
            return _SAFE_FUNCTIONS[node.func.id](*args)
        raise ValueError("Unsupported function call")
    elif isinstance(node, ast.Name):
        if node.id in _SAFE_FUNCTIONS:
            return _SAFE_FUNCTIONS[node.id]
        raise ValueError(f"Unsupported variable name: {node.id}")
    else:
        raise ValueError(f"Unsupported AST node: {type(node)}")


def safe_eval_math(expr_str: str) -> Optional[float]:
    clean = expr_str.replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", ".")
    clean = re.sub(r"\b(mas|más)\b", "+", clean, flags=re.I)
    clean = re.sub(r"\b(menos)\b", "-", clean, flags=re.I)
    clean = re.sub(r"\b(por|multiplicado\s+por)\b", "*", clean, flags=re.I)
    clean = re.sub(r"\b(entre|dividido\s+(?:por|entre))\b", "/", clean, flags=re.I)
    clean = re.sub(r"\b(elevado\s+a\s+(?:la\s+)?)\b", "**", clean, flags=re.I)
    clean = re.sub(r"\braiz\s+cuadrada\s+de\b", "sqrt", clean, flags=re.I)
    clean = re.sub(r"\bra[ií]z\s+de\b", "sqrt", clean, flags=re.I)

    match = re.search(r"([\d\.\s\+\-\*\/\(\)\^%]+|sqrt\s*\([\d\.\s]+\))", clean)
    candidate = match.group(0).strip() if match else clean.strip()
    try:
        tree = ast.parse(candidate, mode="eval")
        return _eval_node(tree.body)
    except Exception as e:
        logger.debug(f"[CalculatorTool] Math eval failed for {expr_str}: {e}")
        return None


def calculate_percentage(text: str) -> Optional[str]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:de)?\s*(\d+(?:\.\d+)?)", text, re.I)
    if not m:
        m = re.search(r"(?:el\s+)?(\d+(?:\.\d+)?)\s*(?:por\s+ciento|porciento)\s*(?:de)?\s*(\d+(?:\.\d+)?)", text, re.I)
    if m:
        pct = float(m.group(1))
        total = float(m.group(2))
        res = (pct / 100.0) * total
        return f"El {pct:g}% de {total:g} es {res:g}."
    return None


def convert_units(text: str) -> Optional[str]:
    clean = text.lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:km|kil[oó]metros?)\s+(?:a|en)\s+(?:millas?)", clean)
    if m:
        val = float(m.group(1))
        return f"{val:g} kilómetros son aproximadamente {val * 0.621371:.2f} millas."
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:millas?)\s+(?:a|en)\s+(?:km|kil[oó]metros?)", clean)
    if m:
        val = float(m.group(1))
        return f"{val:g} millas son aproximadamente {val * 1.60934:.2f} kilómetros."

    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|kilos?|kilogramos?)\s+(?:a|en)\s+(?:libras?)", clean)
    if m:
        val = float(m.group(1))
        return f"{val:g} kilos son aproximadamente {val * 2.20462:.2f} libras."
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:libras?)\s+(?:a|en)\s+(?:kg|kilos?|kilogramos?)", clean)
    if m:
        val = float(m.group(1))
        return f"{val:g} libras son aproximadamente {val / 2.20462:.2f} kilos."

    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:grados?\s+)?(?:celsius|cent[ií]grados?|°c)\s+(?:a|en)\s+(?:fahrenheit|°f)", clean)
    if m:
        val = float(m.group(1))
        f = (val * 9 / 5) + 32
        return f"{val:g}°C equivalen a {f:.1f}°F."
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:grados?\s+)?(?:fahrenheit|°f)\s+(?:a|en)\s+(?:celsius|cent[ií]grados?|°c)", clean)
    if m:
        val = float(m.group(1))
        c = (val - 32) * 5 / 9
        return f"{val:g}°F equivalen a {c:.1f}°C."

    return None


def calculate_dates(text: str) -> Optional[str]:
    clean = text.lower()
    today = date.today()

    if any(w in clean for w in ["navidad", "christmas"]):
        target = date(today.year, 12, 25)
        if target < today:
            target = date(today.year + 1, 12, 25)
        days = (target - today).days
        return f"Quedan {days} días para Navidad."

    if any(w in clean for w in ["año nuevo", "ano nuevo", "fin de año", "fin de ano", "new year"]):
        target = date(today.year, 12, 31)
        if target <= today:
            target = date(today.year + 1, 12, 31)
        days = (target - today).days
        return f"Quedan {days} días para fin de año."

    if any(w in clean for w in ["qué día es hoy", "que dia es hoy", "fecha de hoy", "qué fecha es", "que fecha es"]):
        dias_semana = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
        meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
        dia_nom = dias_semana[today.weekday()]
        mes_nom = meses[today.month - 1]
        return f"Hoy es {dia_nom}, {today.day} de {mes_nom} de {today.year}."

    return None


class CalculatorTool(BaseTool):
    name = "calculator"
    description = "Evaluates math expressions, percentages, unit conversions, and dates instantly."

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        expr = params.get("expression", "").strip()
        calc_type = params.get("type", "math")

        if calc_type == "percentage" or "%" in expr or "por ciento" in expr:
            pct_res = calculate_percentage(expr)
            if pct_res:
                return ToolResult(success=True, result_text=pct_res)

        if calc_type == "unit_conversion":
            unit_res = convert_units(expr)
            if unit_res:
                return ToolResult(success=True, result_text=unit_res)

        if calc_type == "date":
            date_res = calculate_dates(expr)
            if date_res:
                return ToolResult(success=True, result_text=date_res)

        unit_res = convert_units(expr)
        if unit_res:
            return ToolResult(success=True, result_text=unit_res)

        date_res = calculate_dates(expr)
        if date_res:
            return ToolResult(success=True, result_text=date_res)

        res = safe_eval_math(expr)
        if res is not None:
            if isinstance(res, float) and res.is_integer():
                formatted = f"{int(res)}"
            elif isinstance(res, float):
                formatted = f"{res:.4g}"
            else:
                formatted = f"{res}"
            return ToolResult(
                success=True,
                result_text=f"El resultado es {formatted}.",
                data={"result": res}
            )

        return ToolResult(
            success=False,
            result_text=f"No pude calcular la expresión: '{expr}'.",
            error="Calculation failed"
        )
