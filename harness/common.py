import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MYPY = str(Path(sys.executable).with_name("mypy"))
ENV = dict(
    PATH="/usr/bin:/bin",
    LANG="C.UTF-8",
    PYTHONHASHSEED="0",
    PYTHONNOUSERSITE="1",
    PYTHONDONTWRITEBYTECODE="1",
)
FLAGS = [
    "--config-file",
    "empty.ini",
    "--python-version",
    "3.12",
    "--show-column-numbers",
    "--show-error-codes",
    "--no-error-summary",
    "--no-color-output",
    "--no-pretty",
]
