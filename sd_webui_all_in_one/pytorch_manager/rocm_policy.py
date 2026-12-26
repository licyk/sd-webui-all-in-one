"""ROCm 与 AMD 多架构 wheel 选择策略"""

import re
import sys
from typing import cast

from sd_webui_all_in_one.package_analyzer import Requirement, Version
from sd_webui_all_in_one.pytorch_manager.types import (
    PYTORCH_DEVICE_LIST,
    PyTorchDeviceType,
    PyTorchVersionInfo,
    resolve_pytorch_device_type,
)
from sd_webui_all_in_one.pytorch_manager.version_data import PYTORCH_DOWNLOAD_DICT


ROCM_MULTI_ARCH_MIN_MAJOR_VERSION_DICT: dict[PyTorchDeviceType, int] = {
    "rocm10": 10,
    "rocm7": 7,
}
"""AMD 多架构 wheel 类型对应的最低 ROCm 主版本号, 按主版本号从高到低排列"""

ROCM_MULTI_ARCH_PYTORCH_TYPE_LIST: list[PyTorchDeviceType] = ["rocm10", "rocm7"]
"""AMD 多架构 wheel 类型列表, 按优先顺序排列"""

ROCM_OFFICIAL_PYTORCH_TYPE_LIST: list[PyTorchDeviceType] = [dtype for dtype in PYTORCH_DEVICE_LIST if dtype.startswith("rocm") and "." in dtype]
"""PyTorch 官方 ROCm wheel 类型列表"""


def get_available_official_rocm_pytorch_types(
    platform_tag: str | None = None,
) -> list[PyTorchDeviceType]:
    """获取指定平台上版本表实际存在的 PyTorch 官方 ROCm 类型

    Args:
        platform_tag (str | None):
            目标平台标识, 为 None 时使用当前运行平台

    Returns:
        list[PyTorchDeviceType]:
            版本表中该平台存在的官方 ROCm 类型列表, 按类型定义顺序排列
    """
    platform = sys.platform if platform_tag is None else platform_tag
    found: set[PyTorchDeviceType] = set()
    for info in PYTORCH_DOWNLOAD_DICT:
        if platform not in info.get("platform", []):
            continue
        dtype = resolve_pytorch_device_type(info["dtype"])
        if is_official_rocm_dtype(dtype):
            found.add(dtype)
    return [dtype for dtype in ROCM_OFFICIAL_PYTORCH_TYPE_LIST if dtype in found]


def get_rocm_version_line(
    value: str,
) -> tuple[int, int] | None:
    """解析 ROCm 版本号的主版本与次版本

    Args:
        value (str):
            ROCm 版本后缀或设备类型, 例如 `rocm10.1`, `rocm10.1.0`, `ROCm7.14.1`

    Returns:
        tuple[int, int] | None:
            `(主版本, 次版本)`, 无法解析时返回 None
    """
    matched = re.match(r"rocm(\d+)(?:\.(\d+))?", value.strip().casefold())
    if matched is None:
        return None
    return int(matched.group(1)), int(matched.group(2) or 0)


def get_rocm_multi_arch_type(
    suffix: str,
) -> PyTorchDeviceType | None:
    """根据 ROCm 版本后缀获取 AMD 多架构 wheel 类型

    Args:
        suffix (str):
            ROCm 版本后缀, 例如 `rocm7.14.1`, `rocm10.0.0`

    Returns:
        PyTorchDeviceType | None:
            AMD 多架构 wheel 类型, 无法匹配时返回 None
    """
    version_line = get_rocm_version_line(suffix)
    if version_line is None:
        return None
    major = version_line[0]
    for dtype, min_major in ROCM_MULTI_ARCH_MIN_MAJOR_VERSION_DICT.items():
        if major >= min_major:
            return dtype
    return None


def is_official_rocm_dtype(
    dtype: PyTorchDeviceType | str,
) -> bool:
    """判断设备类型是否为 PyTorch 官方 ROCm wheel 类型

    Args:
        dtype (PyTorchDeviceType | str):
            PyTorch 设备类型或版本后缀

    Returns:
        bool:
            属于 PyTorch 官方 ROCm wheel 类型时返回 True
    """
    resolved = resolve_pytorch_device_type(cast(PyTorchDeviceType, dtype))
    return resolved in ROCM_OFFICIAL_PYTORCH_TYPE_LIST


def is_multi_arch_rocm_dtype(
    dtype: PyTorchDeviceType | str,
) -> bool:
    """判断设备类型是否为 AMD 多架构 wheel 类型

    Args:
        dtype (PyTorchDeviceType | str):
            PyTorch 设备类型或版本后缀

    Returns:
        bool:
            属于 AMD 多架构 wheel 类型时返回 True
    """
    resolved = resolve_pytorch_device_type(cast(PyTorchDeviceType, dtype))
    return resolved in ROCM_MULTI_ARCH_PYTORCH_TYPE_LIST


def resolve_rocm_source_dtype(
    dtype: PyTorchDeviceType,
    platform_tag: str | None = None,
) -> PyTorchDeviceType:
    """将 ROCm 设备类型映射为决定发行源的实际类型

    Windows 平台上的 PyTorch 官方 ROCm 类型在存在对应多架构类型时映射到多架构类型,
    其他平台保留官方类型; 非 ROCm 类型和无法映射的旧版本类型按原样返回。

    Args:
        dtype (PyTorchDeviceType):
            PyTorch 设备类型
        platform_tag (str | None):
            目标平台标识, 为 None 时使用当前运行平台

    Returns:
        PyTorchDeviceType:
            决定 PyTorch 镜像源的实际设备类型
    """
    platform = sys.platform if platform_tag is None else platform_tag
    resolved = resolve_pytorch_device_type(dtype)
    if not resolved.startswith("rocm"):
        return resolved
    if is_multi_arch_rocm_dtype(resolved):
        return resolved
    if is_official_rocm_dtype(resolved):
        if platform.casefold().startswith("win"):
            mapped = get_rocm_multi_arch_type(resolved)
            if mapped is not None:
                return mapped
        return resolved
    mapped = get_rocm_multi_arch_type(resolved)
    return mapped or resolved


def is_rocm_preferred_source_switch(
    current_dtype: PyTorchDeviceType,
    target_dtype: PyTorchDeviceType,
) -> bool:
    """判断是否为同主版本下从官方 ROCm 源切换到 AMD 多架构源

    Args:
        current_dtype (PyTorchDeviceType):
            当前设备类型
        target_dtype (PyTorchDeviceType):
            目标设备类型

    Returns:
        bool:
            属于同主版本的官方 ROCm 到多架构切换时返回 True
    """
    current = resolve_pytorch_device_type(current_dtype)
    target = resolve_pytorch_device_type(target_dtype)
    if not is_official_rocm_dtype(current) or not is_multi_arch_rocm_dtype(target):
        return False
    current_line = get_rocm_version_line(current)
    target_line = get_rocm_version_line(target)
    return current_line is not None and target_line is not None and current_line[0] == target_line[0]


def get_pytorch_entry_torch_version(
    info: PyTorchVersionInfo,
) -> Version | None:
    """从 PyTorch 版本表条目中提取 torch 版本

    Args:
        info (PyTorchVersionInfo):
            PyTorch 版本表条目

    Returns:
        Version | None:
            torch 版本, 条目未固定 torch 版本时返回 None
    """
    for package in (info.get("torch_ver") or "").split():
        requirement = Requirement.try_parse(package)
        if requirement is None or requirement.normalized_name != "torch" or not requirement.specifier:
            continue
        return Version.try_parse(requirement.specifier.specifiers[0].version)
    return None


def get_pytorch_entry_rocm_version_line(
    info: PyTorchVersionInfo,
) -> tuple[int, int] | None:
    """从 PyTorch 版本表条目中提取 ROCm 版本线

    Args:
        info (PyTorchVersionInfo):
            PyTorch 版本表条目

    Returns:
        tuple[int, int] | None:
            ROCm 版本线, 条目不含 ROCm 本地版本后缀时返回 None
    """
    version = get_pytorch_entry_torch_version(info)
    if version is None or version.local is None:
        return None
    return get_rocm_version_line(version.local)


def find_latest_multi_arch_entry_for_rocm_line(
    version_line: tuple[int, int],
    platform_tag: str | None = None,
) -> PyTorchVersionInfo | None:
    """查找指定 ROCm 版本线在目标平台上的最新 AMD 多架构版本表条目

    Args:
        version_line (tuple[int, int]):
            ROCm 主版本与次版本
        platform_tag (str | None):
            目标平台标识, 为 None 时使用当前运行平台

    Returns:
        PyTorchVersionInfo | None:
            最新的 AMD 多架构版本表条目, 不存在时返回 None
    """
    platform = sys.platform if platform_tag is None else platform_tag
    best: PyTorchVersionInfo | None = None
    best_key: tuple[Version, Version] | None = None
    for info in PYTORCH_DOWNLOAD_DICT:
        if not is_multi_arch_rocm_dtype(info["dtype"]):
            continue
        if platform not in info.get("platform", []):
            continue
        if get_pytorch_entry_rocm_version_line(info) != version_line:
            continue
        version = get_pytorch_entry_torch_version(info)
        if version is None:
            continue
        key = (version.without_local(), version)
        if best_key is None or key > best_key:
            best = info
            best_key = key
    return best


def find_preferred_rocm_dtype_for_torch_version(
    torch_ver: str,
    platform_tag: str | None = None,
) -> PyTorchDeviceType | None:
    """根据 torch 版本查找目标平台优先使用的 AMD 多架构设备类型

    Args:
        torch_ver (str):
            torch 版本号
        platform_tag (str | None):
            目标平台标识, 为 None 时使用当前运行平台

    Returns:
        PyTorchDeviceType | None:
            匹配该 torch 版本的 AMD 多架构设备类型, 不存在时返回 None
    """
    target = Version.try_parse(torch_ver)
    if target is None:
        return None
    target_public = target.without_local()
    platform = sys.platform if platform_tag is None else platform_tag
    for dtype in ROCM_MULTI_ARCH_PYTORCH_TYPE_LIST:
        for info in PYTORCH_DOWNLOAD_DICT:
            if resolve_pytorch_device_type(info["dtype"]) != dtype:
                continue
            if platform not in info.get("platform", []):
                continue
            version = get_pytorch_entry_torch_version(info)
            if version is not None and version.without_local() == target_public:
                return dtype
    return None
