"""更新工具"""

import re
import sys
from pathlib import Path

from sd_webui_all_in_one.mirror_manager import get_auto_pypi_mirror_config
from sd_webui_all_in_one.cmd import run_cmd
from sd_webui_all_in_one.package_analyzer import (
    Version,
    get_package_version_from_library,
)
from sd_webui_all_in_one.logger import get_logger
from sd_webui_all_in_one.config import (
    LOGGER_LEVEL,
    LOGGER_COLOR,
    UV_MINIMUM_VER,
    PIP_MINIMUM_VER,
    ARIA2_MINIMUM_VER,
    LOGGER_NAME,
)


logger = get_logger(
    name=LOGGER_NAME,
    level=LOGGER_LEVEL,
    color=LOGGER_COLOR,
)


def check_and_update_uv(
    custom_env: dict[str, str] | None = None,
    *,
    auto_mirror: bool = True,
) -> None:
    """检查 uv 版本并尝试更新

    Args:
        auto_mirror: 更新工具时是否自动选择镜像源。
        custom_env (dict[str, str] | None):
            自定义环境变量

    Raises:
        RuntimeError:
            更新 uv 发生错误时
    """
    ver = get_package_version_from_library("uv")
    if ver is None:
        logger.info("安装 uv 中")
    else:
        current = Version.try_parse(ver)
        if current is None:
            logger.warning("无法解析已安装的 uv 版本, 尝试重新安装 uv: %s", ver)
        elif current >= Version.parse(UV_MINIMUM_VER):
            return
        else:
            logger.info("更新 uv 中")

    try:
        if auto_mirror:
            custom_env = get_auto_pypi_mirror_config(custom_env)
        run_cmd(
            [Path(sys.executable).as_posix(), "-m", "pip", "install", "uv", "--upgrade"],
            custom_env=custom_env,
        )
        logger.info("uv 更新完成")
    except RuntimeError as e:
        raise RuntimeError(f"更新 uv 时发生错误: {e}") from e


def check_and_update_pip(
    custom_env: dict[str, str] | None = None,
    *,
    auto_mirror: bool = True,
) -> None:
    """检查 Pip 版本并尝试更新

    Args:
        auto_mirror: 更新工具时是否自动选择镜像源。
        custom_env (dict[str, str] | None):
            自定义环境变量

    Raises:
        RuntimeError:
            更新 Pip 发生错误时
    """
    ver = get_package_version_from_library("pip")
    current = Version.try_parse(ver) if ver is not None else None
    if current is not None:
        if current >= Version.parse(PIP_MINIMUM_VER):
            return
        logger.info("更新 Pip 中")
    else:
        logger.info("安装 Pip 中")
        try:
            run_cmd([Path(sys.executable).as_posix(), "-m", "ensurepip"])
        except RuntimeError as e:
            raise RuntimeError(f"安装 Pip 时发生错误: {e}") from e

    try:
        if auto_mirror:
            custom_env = get_auto_pypi_mirror_config(custom_env)
        run_cmd(
            [Path(sys.executable).as_posix(), "-m", "pip", "install", "pip", "--upgrade"],
            custom_env=custom_env,
        )
        logger.info("Pip 更新完成")
    except RuntimeError as e:
        raise RuntimeError(f"更新 Pip 时发生错误: {e}") from e


def get_aria2_ver() -> str | None:
    """获取 Aria2 版本

    Returns:
        (str | None):
            Aria2 版本号
    """
    try:
        aria2_output = run_cmd(["aria2c", "--version"], live=False).strip().splitlines()
    except FileNotFoundError:
        logger.debug("未找到 aria2c 可执行文件")
        return None
    except (RuntimeError, OSError) as e:
        logger.warning("获取 Aria2 版本失败: %s", e)
        return None

    for text in aria2_output:
        version_match = re.search(r"aria2 version (\d+\.\d+\.\d+)", text)
        if version_match:
            return version_match.group(1)

    return None


def check_aria2_version() -> bool:
    """检查 Aria2 是否需要更新

    Returns:
        bool:
            当 Aria2 需要更新时则返回 True, 无法获取 Aria2 版本时也视为需要更新
    """
    ver = get_aria2_ver()
    if ver is None:
        return True
    try:
        return Version.parse(ver) < Version.parse(ARIA2_MINIMUM_VER)
    except ValueError as e:
        logger.warning("无法解析 Aria2 版本 '%s', 视为需要更新: %s", ver, e)
        return True
