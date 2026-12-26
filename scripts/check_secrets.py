"""Pre-commit guard: block private files, and any staged copy of your own key or token.

Only file names are ever printed, never file contents.
"""

import json
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def forbidden(path: str) -> bool:
    parts = PurePosixPath(path.lower()).parts
    name = parts[-1]
    return (parts[0] in {".secrets", "data", ".venv"} or name == ".env"
            or name.endswith((".fit", ".zip", ".log")))


def keychain_password(email: str) -> bytes:
    """Read with the project's own Python, which stored it and has keyring installed."""
    python = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    code = ("import sys, keyring; "
            "print(keyring.get_password('personal-garmin-mcp:everfit', sys.argv[1]) or '', end='')")
    try:
        return subprocess.run([str(python), "-c", code, email], capture_output=True, timeout=30,
                              check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return b""


def private_values() -> list[bytes]:
    values = []
    try:
        values.append((ROOT / ".secrets" / "api-key").read_bytes().removeprefix(b"\xef\xbb\xbf").strip())
    except OSError:
        pass
    try:
        cache = json.loads((ROOT / ".secrets" / "bearer-token.json").read_text(encoding="utf-8"))
        values.append(cache["access_token"].encode())
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    try:
        session = json.loads((ROOT / ".secrets" / "everfit-session.json").read_text(encoding="utf-8"))
        values.append(session["token"].encode())
        values.append(keychain_password(session["email"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return [v for v in values if len(v) >= 8]


def main() -> int:
    staged = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").decode().split("\0")
    values = private_values()
    problems = []
    for path in filter(None, staged):
        if forbidden(path):
            problems.append(f"{path}: private file, must not be committed")
        elif values and any(v in git("show", f":{path}") for v in values):
            problems.append(f"{path}: contains your Garmin API key or token")
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
