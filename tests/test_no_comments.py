import ast
import io
import re
import tokenize
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent


def _python_files() -> list[Path]:
    files: list[Path] = []
    for folder in ("backend", "tests"):
        base = REPO_ROOT / folder
        if base.exists():
            files.extend(sorted(base.rglob("*.py")))
    return files


def _typescript_files() -> list[Path]:
    src = REPO_ROOT / "frontend" / "src"
    if not src.exists():
        return []
    files: list[Path] = []
    files.extend(sorted(src.rglob("*.ts")))
    files.extend(sorted(src.rglob("*.tsx")))
    return files


def _strip_ts_strings(source: str) -> str:
    pattern = re.compile(
        r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`(?:\\.|[^`\\])*`',
        re.DOTALL,
    )
    return pattern.sub('""', source)


def test_zero_inline_comments_in_python_sources() -> None:
    violations: list[str] = []
    for py_path in _python_files():
        content = py_path.read_text(encoding="utf-8")
        tokens = tokenize.generate_tokens(io.StringIO(content).readline)
        for tok_type, tok_str, start, _, _ in tokens:
            if tok_type == tokenize.COMMENT:
                violations.append(f"{py_path.relative_to(REPO_ROOT)}:{start[0]} -> {tok_str}")

        tree = ast.parse(content, filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if (
                    node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    lineno = node.body[0].lineno
                    violations.append(f"{py_path.relative_to(REPO_ROOT)}:{lineno} -> docstring")

    assert not violations, "Inline comments/docstrings found:\n" + "\n".join(violations)


def test_zero_inline_comments_in_typescript_sources() -> None:
    violations: list[str] = []
    for ts_path in _typescript_files():
        content = ts_path.read_text(encoding="utf-8")
        stripped = _strip_ts_strings(content)
        if "//" in stripped or "/*" in stripped:
            for idx, line in enumerate(stripped.splitlines(), start=1):
                if "//" in line or "/*" in line:
                    violations.append(f"{ts_path.relative_to(REPO_ROOT)}:{idx}")
    assert not violations, "TypeScript comments found:\n" + "\n".join(violations)
