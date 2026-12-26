"""PyTorch 类型兼容性判断"""

from collections.abc import Sequence

from sd_webui_all_in_one.pytorch_manager import (
    PYTORCH_DEVICE_TYPE_ALIAS_DICT,
    normalize_pytorch_version_suffix,
)
from sd_webui_all_in_one.pytorch_manager.rocm_policy import (
    get_rocm_version_line,
    is_multi_arch_rocm_dtype,
    is_official_rocm_dtype,
)


def _is_rocm_version_compatible(
    torch_type: str,
    available_types: Sequence[str],
) -> bool:
    """检查 ROCm 版本是否兼容

    支持小版本号匹配，例如：
    - torch_type="rocm7.2.1" 可以匹配 available_types 中的 "rocm7.2"
    - torch_type="rocm6.2.4" 可以匹配 available_types 中的 "rocm6.2"

    同时支持平台专用类型匹配，例如：
    - Windows 上的 ROCm 类型根据 ROCm 主版本号匹配 "rocm7" / "rocm10"
    - Linux 上 AMD 多架构 wheel 类型 (如 "rocm7.14.1", "rocm10.0.0") 根据 ROCm 主版本号匹配 "rocm7" / "rocm10"
    - Linux 上 PyTorch 官方 ROCm 类型与同主版本的 AMD 多架构类型互相兼容 (如 "rocm10.1" 兼容 "rocm10")
    - 旧版类型名称 "rocm_win" / "rocm_linux" 等价于 "rocm10"

    Args:
        torch_type: 当前安装的 PyTorch ROCm 类型
        available_types: 可用的设备类型列表

    Returns:
        bool: 如果版本兼容则返回 True
    """
    if not torch_type.startswith("rocm"):
        return False

    for available_type in available_types:
        if not available_type.startswith("rocm"):
            continue

        # 提取主版本号（例如：rocm7.2.1 -> rocm7.2）
        torch_parts = torch_type.split(".")
        available_parts = available_type.split(".")

        # 比较前两个部分（rocm + 主版本号）
        if len(torch_parts) >= 2 and len(available_parts) >= 2:
            if torch_parts[0] == available_parts[0] and torch_parts[1] == available_parts[1]:
                return True

    normalized_types = {PYTORCH_DEVICE_TYPE_ALIAS_DICT.get(x, x) for x in available_types}
    normalized_torch_type = normalize_pytorch_version_suffix(torch_type)
    if normalized_torch_type in normalized_types:
        return True
    if normalized_torch_type is not None and is_official_rocm_dtype(normalized_torch_type):
        torch_line = get_rocm_version_line(normalized_torch_type)
        for available_type in normalized_types:
            if not is_multi_arch_rocm_dtype(available_type):
                continue
            available_line = get_rocm_version_line(available_type)
            if torch_line is not None and available_line is not None and torch_line[0] == available_line[0]:
                return True
    return False


def _is_ipex_version(
    torch_type: str,
    available_types: Sequence[str],
) -> bool:
    """检查 IPEX 版本是否兼容

    Args:
        torch_type: 当前安装的 PyTorch ROCm 类型
        available_types: 可用的设备类型列表

    Returns:
        bool: 如果版本兼容则返回 True
    """
    return all(i in available_types for i in ["xpu", "ipex_legacy_arc"]) and torch_type in ["gite9ebda2", "git7bcf7da", "cxx11.abi"]
