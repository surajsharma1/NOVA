"""Spoken arithmetic ("what is 25 times 4", "twelve plus thirty five", "15 percent of 200") evaluated safely: the text is turned into
a tiny expression of numbers and + - * / ** only, parsed with `ast`, never `eval`."""
import ast
import operator
import re

ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
        "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
MAX_EXPR_LEN, MAX_POWER = 120, 12
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg}
_WORD_OPS = [(r"\bto the power of\b", "**"), (r"\braised to\b", "**"), (r"\bmultiplied by\b", "*"), (r"\bdivided by\b", "/"),
             (r"\bover\b", "/"), (r"\btimes\b", "*"), (r"\bplus\b", "+"), (r"\bminus\b", "-"), (r"\bx\b", "*"), (r"×", "*"), (r"÷", "/")]
_NUM_WORD = "|".join(sorted([*ONES, *TENS, "hundred", "thousand"], key=len, reverse=True))
_NUM_RUN = re.compile(rf"\b(?:(?:{_NUM_WORD})(?:[\s-]+(?:and\s+)?(?:{_NUM_WORD}))*)\b")


def words_to_digits(text: str) -> str:
    """"fifty five" -> "55", "two hundred and five" -> "205"; other text is untouched."""
    def convert(m):
        total, current = 0, 0
        for w in re.split(r"[\s-]+", m.group()):
            if w == "and":
                continue
            if w in ONES:
                current += ONES[w]
            elif w in TENS:
                current += TENS[w]
            elif w == "hundred":
                current = max(current, 1) * 100
            elif w == "thousand":
                total, current = total + max(current, 1) * 1000, 0
        return str(total + current)
    return _NUM_RUN.sub(convert, text)


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_POWER:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](left, right)
    raise ValueError("not arithmetic")


def to_expression(text: str):
    """Spoken arithmetic -> expression string, or None when the text is not arithmetic."""
    t = words_to_digits(text.lower())
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s*of\s*(\d+(?:\.\d+)?)", r"(\1/100*\2)", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*squared\b", r"(\1**2)", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*cubed\b", r"(\1**3)", t)
    for pattern, symbol in _WORD_OPS:
        t = re.sub(pattern, f" {symbol} ", t)
    t = re.sub(r"(?<=\d)\s*,\s*(?=\d{3}\b)", "", t)
    t = re.sub(r"\b(?:what is|what's|whats|calculate|compute|how much is|equals?|the answer to|solve)\b", " ", t)
    t = re.sub(r"[?=]|\bplease\b", " ", t).strip()
    if not t or len(t) > MAX_EXPR_LEN or not re.fullmatch(r"[\d\s.+\-*/()]+", t) or not re.search(r"\d\s*(?:\*\*|[+\-*/])\s*\(?-?\d|\(.*\)", t):
        return None
    return re.sub(r"\s+", "", t)


def calculate(text: str):
    """Number for spoken arithmetic, or None."""
    expr = to_expression(text)
    if expr is None:
        return None
    try:
        value = _eval(ast.parse(expr, mode="eval"))
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, RecursionError):
        return None
    return round(value, 6)


def speak_number(value) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.6g}"
