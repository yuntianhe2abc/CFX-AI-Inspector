from __future__ import annotations

import ast
from pathlib import Path


def check_python_script_text(script_text: str) -> tuple[bool, str]:
    try:
        tree = ast.parse(script_text)
        compile(tree, filename="<generated_validator>", mode="exec")
        return True, "ok"
    except Exception as exc:
        return False, str(exc)


def check_python_script_file(path: str) -> tuple[bool, str]:
    p = Path(path).resolve()
    text = p.read_text(encoding="utf-8")
    return check_python_script_text(text)
