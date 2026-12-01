import logging
import os
import subprocess
import sys
from pathlib import Path

from app.utils.logger import Logger


def test_logger_uses_standard_logging(caplog):
    with caplog.at_level(logging.INFO, logger="otp"):
        Logger.info("message", "details")
    assert "message details" in caplog.text


def test_import_does_not_create_log_files(tmp_path):
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "PYTHONPATH": str(root), "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run(
        [sys.executable, "-c", "import app.utils.logger"],
        cwd=tmp_path,
        env=env,
        check=True,
    )
    assert list(tmp_path.iterdir()) == []
