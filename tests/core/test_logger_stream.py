"""扩展来宾的 stdout 必须只包含协议消息。"""

import os
import subprocess
import sys
from pathlib import Path


def test_catalog_logging_keeps_protocol_stdout_clean():
    command = """
from sd_webui_all_in_one.base_manager.version_manager import parse_pypi_versions
parse_pypi_versions({"releases": {"1.0": [{"packagetype": "bdist_wheel"}]}})
print("protocol")
"""
    result = subprocess.run(
        [sys.executable, "-c", command],
        env=dict(os.environ, SD_WEBUI_ALL_IN_ONE_LOGGER_STREAM="stderr", SD_WEBUI_ALL_IN_ONE_LOGGER_LEVEL="20"),
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        check=True,
        text=True,
    )
    assert result.stdout.strip() == "protocol"
    assert result.stderr.strip()
