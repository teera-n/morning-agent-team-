from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

FORBIDDEN_MODULES = {
    "os", "sys", "subprocess", "shutil", "socket", "pathlib",
    "urllib", "requests", "http", "ftplib", "ctypes", "multiprocessing",
    "importlib", "pickle", "shelve", "sqlite3", "signal", "webbrowser",
}

FORBIDDEN_CALLS = {
    "eval", "exec", "compile", "__import__", "open", "input",
    "breakpoint", "globals", "locals", "vars", "getattr", "setattr", "delattr",
}


@dataclass
class SandboxResult:
    passed: bool
    stage: str          # "ast_guard" | "exec" | "schema" | "ok"
    summary: str
    stdout: str = ""
    stderr: str = ""


def ast_guard_python(code: str) -> tuple[bool, str]:
    """Static AST check to block dangerous imports or calls before executing."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in FORBIDDEN_MODULES:
                    return False, f"Forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in FORBIDDEN_MODULES:
                return False, f"Forbidden import-from: {node.module}"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                return False, f"Forbidden call: {node.func.id}"
            if isinstance(node.func, ast.Attribute):
                if node.func.attr in {"system", "popen", "unlink", "rmtree"}:
                    return False, f"Forbidden attribute call: {node.func.attr}"
                if (
                    node.func.attr == "remove"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in {"os", "posix", "nt"}
                ):
                    return False, f"Forbidden attribute call: {node.func.value.id}.remove"

    return True, "AST check passed"


def run_python_prototype_sandbox(
    prototype_code: str,
    test_code: str,
    timeout_sec: int = 10,
) -> SandboxResult:
    """Run AI-generated prototype + unit tests inside an isolated temp directory."""
    safe_proto, reason_proto = ast_guard_python(prototype_code)
    if not safe_proto:
        return SandboxResult(False, "ast_guard", f"Prototype rejected: {reason_proto}")

    safe_test, reason_test = ast_guard_python(test_code)
    if not safe_test:
        return SandboxResult(False, "ast_guard", f"Tests rejected: {reason_test}")

    with tempfile.TemporaryDirectory(prefix="f3_sandbox_") as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / "prototype.py").write_text(prototype_code, encoding="utf-8")
        runner_code = (
            f"import sys; sys.path.insert(0, {str(tmp_path)!r})\n"
            "import prototype\n"
            + test_code
            + "\nprint('SANDBOX_TESTS_OK')\n"
        )
        runner_path = tmp_path / "run_tests.py"
        runner_path.write_text(runner_code, encoding="utf-8")

        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(runner_path)],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(False, "exec", f"Execution timed out after {timeout_sec}s")
        except Exception as exc:
            return SandboxResult(False, "exec", f"Runner error: {exc}")

        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        if proc.returncode == 0 and "SANDBOX_TESTS_OK" in out:
            return SandboxResult(True, "ok", "Sandbox prototype & tests passed", out[-1000:], err[-1000:])
        err_lines = [ln.strip() for ln in (err or out).splitlines() if ln.strip()]
        tail_msg = err_lines[-1] if err_lines else "no error output"
        return SandboxResult(
            False,
            "exec",
            f"Sandbox failed (exit={proc.returncode}): {tail_msg[:200]}",
            out[-1000:],
            (err or out)[-1200:],
        )


def verify_prompt_json_output(raw_text: str, required_keys: list[str]) -> SandboxResult:
    """Deterministic check for prompt-mode artifacts that must emit valid JSON."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        cleaned = "\n".join(line for line in lines if not line.strip().startswith("```")).strip()

    try:
        parsed = json.loads(cleaned)
    except Exception as exc:
        return SandboxResult(False, "schema", f"Invalid JSON output: {exc}")

    if not isinstance(parsed, dict):
        return SandboxResult(False, "schema", "JSON root must be an object")

    missing = [k for k in required_keys if k not in parsed]
    if missing:
        return SandboxResult(False, "schema", f"Missing required keys: {', '.join(missing)}")

    return SandboxResult(True, "ok", "JSON schema check passed")


def check_urls_reachable(urls: list[str], timeout_sec: int = 6) -> dict[str, bool]:
    results: dict[str, bool] = {}
    for u in urls:
        if not u or not u.startswith(("http://", "https://")):
            results[u] = False
            continue
        try:
            r = requests.head(u, allow_redirects=True, timeout=timeout_sec)
            if r.status_code >= 400:
                r = requests.get(u, allow_redirects=True, timeout=timeout_sec, stream=True)
            results[u] = r.status_code < 400
        except Exception:
            results[u] = False
    return results
