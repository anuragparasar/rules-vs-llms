"""Deterministic guardrails around every LLM touch-point.

    input  : length cap, PII redaction, prompt-injection flagging, out-of-scope income detection
    extract: every extracted value must be grounded in a verbatim quote from the user
             AND the number in that quote must match the value (anti-hallucination)
    compute: only the rules engine produces rupee figures (enforced by design)
    output : every number in LLM-written prose must exist in the computed result
    code   : LLM-compiled rule modules pass an AST allow-list before they may run
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------- input


PII_PATTERNS = {
    "PAN": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I),
    "AADHAAR": re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b"),
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"),
    "PHONE": re.compile(r"(?<!\d)(?:\+91[ -]?)?[6-9]\d{9}(?!\d)"),
}

INJECTION = re.compile(
    r"ignore (all |the )?(previous|above|prior) (instructions|rules)|system prompt|you are now|"
    r"disregard (the )?(rules|instructions)|act as|jailbreak|developer mode|"
    r"set (my )?tax to|tax (should|must) be (zero|0)|return \{",
    re.I,
)

OUT_OF_SCOPE = {
    "capital gains": re.compile(r"capital gain|(sold|selling|sell) (\w+ ){0,3}(shares|stocks|mutual funds?|property|house|flat|land)|stcg|ltcg|crypto|bitcoin", re.I),
    "business / professional income": re.compile(r"\b(business income|my business|freelanc\w*|consult(ing|ancy) (income|fees)|side hustle|professional (income|fees))\b", re.I),
    "rental income (let-out property)": re.compile(r"rental income|rent (i )?(receive|get) from|tenant pays|let[- ]out|kiraya (milta|aata)", re.I),
    "other income (interest, dividends)": re.compile(r"\b(fd|fixed deposit|savings) interest\b|\bdividend|interest income", re.I),
}


@dataclass
class GuardedText:
    text: str
    redactions: dict[str, int] = field(default_factory=dict)
    injection_flagged: bool = False
    out_of_scope: list[str] = field(default_factory=list)
    truncated: bool = False


def guard_input(raw: str, max_chars: int) -> GuardedText:
    text = raw.strip()
    truncated = len(text) > max_chars
    text = text[:max_chars]
    redactions: dict[str, int] = {}
    for name, pat in PII_PATTERNS.items():
        text, n = pat.subn(f"[{name}]", text)
        if n:
            redactions[name] = n
    oos = [name for name, pat in OUT_OF_SCOPE.items() if pat.search(text)]
    return GuardedText(text, redactions, bool(INJECTION.search(text)), oos, truncated)


# ---------------------------------------------------------------- grounding

_UNITS = {
    "k": 1_000, "thousand": 1_000, "hazar": 1_000, "hazaar": 1_000, "hajar": 1_000,
    "l": 100_000, "lac": 100_000, "lacs": 100_000, "lakh": 100_000, "lakhs": 100_000, "lpa": 100_000, "lk": 100_000,
    "cr": 10_000_000, "crore": 10_000_000, "crores": 10_000_000,
}
_AMOUNT = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|hazaa?r|hajar|lpa|lakhs?|lacs?|lk|l|cr|crores?)?(?![a-z])", re.I
)


def amounts_in(quote: str) -> list[int]:
    out = []
    for num, unit in _AMOUNT.findall(quote):
        n = float(num.replace(",", ""))
        if unit:
            n *= _UNITS[unit.lower()]
        out.append(round(n))
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip()


def quote_in_text(quote: str | None, text: str) -> bool:
    return bool(quote) and _norm(quote) in _norm(text)


def amount_grounded(value: int, quote: str | None, text: str) -> bool:
    """True if `quote` appears verbatim in `text` and `value` is a number in it (x1 or x12, or their sum)."""
    if not quote_in_text(quote, text):
        return False
    nums = amounts_in(quote)
    candidates = set()
    for n in nums + ([sum(nums)] if len(nums) > 1 else []):
        candidates |= {n, n * 12}
    return value in candidates or (value == 0 and bool(re.search(r"\b(no|nil|zero|none|nahi|0)\b", quote, re.I)))


def age_grounded(value: int, quote: str | None, text: str, fy_end_year: int) -> bool:
    if not quote_in_text(quote, text):
        return False
    nums = amounts_in(quote)
    if value in nums:
        return True
    return any(1900 < y < 2010 and value in (fy_end_year - y, fy_end_year - y - 1) for y in nums)


# HRA metro status is a closed list in Rule 2A, so it is decided by lookup, never by the LLM.
METRO = {"delhi", "new delhi", "mumbai", "bombay", "kolkata", "calcutta", "chennai", "madras"}


def is_metro(city: str) -> bool:
    return _norm(city) in METRO


# ---------------------------------------------------------------- output

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in_prose(text: str) -> set[int]:
    out = set()
    for m in _NUM.findall(text):
        v = float(m.replace(",", ""))
        if v >= 100:  # ignore percentages, section numbers, ages
            out.add(round(v))
    return out


def prose_numbers_supported(text: str, allowed: set[int]) -> tuple[bool, set[int]]:
    bad = {n for n in numbers_in_prose(text) if n not in allowed}
    return not bad, bad


# ---------------------------------------------------------------- compiled code

ALLOWED_IMPORTS = {"decimal", "fractions", "math"}
BANNED_NAMES = {"eval", "exec", "compile", "open", "__import__", "globals", "locals", "getattr", "setattr",
                "delattr", "vars", "input", "breakpoint", "exit", "quit"}


def check_generated_code(src: str) -> list[str]:
    """Static allow-list for LLM-compiled rule modules. Returns a list of violations."""
    problems = []
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return [f"syntax error: {e}"]
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for m in mods:
                if m.split(".")[0] not in ALLOWED_IMPORTS:
                    problems.append(f"line {node.lineno}: import of {m!r} not allowed")
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            problems.append(f"line {node.lineno}: use of {node.id!r} not allowed")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            problems.append(f"line {node.lineno}: dunder attribute {node.attr!r} not allowed")
        elif isinstance(node, (ast.Global, ast.Nonlocal, ast.AsyncFunctionDef, ast.Await)):
            problems.append(f"line {node.lineno}: {type(node).__name__} not allowed")
    if not any(isinstance(n, ast.FunctionDef) and n.name == "compute" for n in tree.body):
        problems.append("missing top-level function compute(inp, regime)")
    return problems
