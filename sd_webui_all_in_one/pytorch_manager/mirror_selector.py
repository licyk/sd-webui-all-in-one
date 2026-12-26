"""镜像选择处理"""

import re
import sys
from collections.abc import Iterable
from typing import cast

from sd_webui_all_in_one.package_analyzer import CommonVersionComparison
from sd_webui_all_in_one.pytorch_manager.gpu_detector import (
    get_cuda_comp_cap,
    get_cuda_version,
)
from sd_webui_all_in_one.pytorch_manager.mirror_data import (
    PYTORCH_MIRROR_DICT,
    PYTORCH_MIRROR_NJU_DICT,
    PYTORCH_ROCM_MIRROR_DICT,
)
from sd_webui_all_in_one.pytorch_manager.types import (
    PYTORCH_DEVICE_LIST,
    PyTorchMirrorInfo,
    PyTorchDeviceTypeCategory,
    PyTorchDeviceType,
    resolve_pytorch_device_type,
)
from sd_webui_all_in_one.utils import load_source_directly


ROCM_MULTI_ARCH_MIN_MAJOR_VERSION_DICT: dict[PyTorchDeviceType, int] = {
    "rocm10": 10,
    "rocm7": 7,
}
"""AMD 多架构 wheel 类型对应的最低 ROCm 主版本号, 按主版本号从高到低排列"""


def _get_rocm_multi_arch_type(
    suffix: str,
) -> PyTorchDeviceType:
    """根据 ROCm 版本后缀的主版本号获取 AMD 多架构 wheel 类型

    Args:
        suffix (str):
            ROCm 版本后缀, 例如 `rocm7.14.1`, `rocm10.0.0`

    Returns:
        PyTorchDeviceType:
            AMD 多架构 wheel 类型, 无法解析主版本号时返回 `rocm7`
    """
    matched = re.match(r"rocm(\d+)", suffix)
    major = int(matched.group(1)) if matched else 0
    for dtype, min_major in ROCM_MULTI_ARCH_MIN_MAJOR_VERSION_DICT.items():
        if major >= min_major:
            return dtype
    return "rocm7"


def normalize_pytorch_version_suffix(
    suffix: str,
    platform_tag: str | None = None,
) -> PyTorchDeviceType | None:
    """将 PyTorch 版本后缀规范化为设备类型。

    ROCm 后缀的处理规则:
    - `rocm7` / `rocm10` 按原样返回, 旧版类型名称 `rocm_win` / `rocm_linux` 视为 `rocm10`
    - Windows 平台上的 ROCm 后缀统一视为 AMD 多架构 wheel, 根据 ROCm 主版本号返回 `rocm7` / `rocm10`
    - 其他平台上 PyTorch 官方 ROCm 后缀 (如 `rocm7.2`) 按原样返回, 其余 ROCm 后缀
      (如 AMD 多架构 wheel 的 `rocm7.14.1`, `rocm10.0.0`) 根据 ROCm 主版本号返回 `rocm7` / `rocm10`

    Args:
        suffix (str):
            PyTorch 版本中的本地版本后缀。
        platform_tag (str | None):
            目标平台标识。为 None 时使用当前运行平台。

    Returns:
        PyTorchDeviceType | None:
            可识别的 PyTorch 设备类型；后缀无法识别时返回 None。
    """
    platform_tag = sys.platform if platform_tag is None else platform_tag
    normalized_suffix = suffix.strip().casefold()

    if normalized_suffix in ("rocm_win", "rocm_linux") or normalized_suffix in ROCM_MULTI_ARCH_MIN_MAJOR_VERSION_DICT:
        return resolve_pytorch_device_type(cast(PyTorchDeviceType, normalized_suffix))
    if normalized_suffix.startswith("rocm"):
        if platform_tag.casefold().startswith("win"):
            return _get_rocm_multi_arch_type(normalized_suffix)
        if normalized_suffix in PYTORCH_DEVICE_LIST:
            return cast(PyTorchDeviceType, normalized_suffix)
        return _get_rocm_multi_arch_type(normalized_suffix)
    if normalized_suffix in PYTORCH_DEVICE_LIST:
        return cast(PyTorchDeviceType, normalized_suffix)
    return None


def infer_pytorch_device_type(
    versions: Iterable[str],
    platform_tag: str | None = None,
) -> PyTorchDeviceType | None:
    """从 PyTorch 版本字符串推断设备类型。

    Args:
        versions (Iterable[str]):
            待检查的 PyTorch 相关包版本字符串。
        platform_tag (str | None):
            目标平台标识。为 None 时使用当前运行平台。

    Returns:
        PyTorchDeviceType | None:
            首个可识别的 PyTorch 设备类型；没有可识别的版本后缀时返回 None。
    """
    for version in versions:
        if "+" not in version:
            continue
        suffix = version.split("+", 1)[1]
        dtype = normalize_pytorch_version_suffix(suffix, platform_tag=platform_tag)
        if dtype is not None:
            return dtype
    return None


def get_pytorch_mirror_type_cuda(
    torch_ver: str,
) -> PyTorchDeviceType:
    """获取 CUDA 类型的 PyTorch 镜像源类型

    Args:
        torch_ver (str): PyTorch 版本
    Returns:
        PyTorchDeviceType: CUDA 类型的 PyTorch 镜像源类型
    """
    # cu118: 2.0.0 ~ 2.4.0
    # cu121: 2.1.1 ~ 2.4.0
    # cu124: 2.4.0 ~ 2.6.0
    # cu126: 2.6.0 ~ 2.7.1
    # cu128: 2.7.0 ~ 2.7.1
    # cu129: 2.8.0
    # cu130: 2.9.0 ~ 2.11.0
    # cu132: 2.12.0 ~
    # cu134: 2.15.0 ~
    # cu135: 2.16.0 ~
    cuda_comp_cap = get_cuda_comp_cap()
    cuda_support_ver = get_cuda_version()

    torch_version = CommonVersionComparison(torch_ver)
    cuda_support_version = CommonVersionComparison(str(int(cuda_support_ver * 10)))

    if torch_version < CommonVersionComparison("2.0.0"):
        # torch < 2.0.0: default cu11x
        return "all"
    if CommonVersionComparison("2.0.0") <= torch_version < CommonVersionComparison("2.3.0"):
        # 2.0.0 <= torch < 2.3.0: default cu118
        return "cu118"
    if CommonVersionComparison("2.3.0") <= torch_version < CommonVersionComparison("2.4.1"):
        # 2.3.0 <= torch < 2.4.1: default cu121
        if cuda_support_version < CommonVersionComparison("121"):
            if cuda_support_version >= CommonVersionComparison("118"):
                return "cu118"
        return "cu121"
    if CommonVersionComparison("2.4.0") <= torch_version < CommonVersionComparison("2.6.0"):
        # 2.4.0 <= torch < 2.6.0: default cu124
        if cuda_support_version < CommonVersionComparison("124"):
            if cuda_support_version >= CommonVersionComparison("121"):
                return "cu121"
            if cuda_support_version >= CommonVersionComparison("118"):
                return "cu118"
        return "cu124"
    if CommonVersionComparison("2.6.0") <= torch_version < CommonVersionComparison("2.7.0"):
        # 2.6.0 <= torch < 2.7.0: default cu126
        if cuda_support_version < CommonVersionComparison("126"):
            if cuda_support_version >= CommonVersionComparison("124"):
                return "cu124"
        if CommonVersionComparison(cuda_comp_cap) > CommonVersionComparison("10.0"):
            if cuda_support_version >= CommonVersionComparison("128"):
                return "cu128"
        return "cu126"
    if CommonVersionComparison("2.7.0") <= torch_version < CommonVersionComparison("2.8.0"):
        # 2.7.0 <= torch < 2.8.0: default cu128
        if cuda_support_version < CommonVersionComparison("128"):
            if cuda_support_version > CommonVersionComparison("126"):
                return "cu126"
        return "cu128"
    if CommonVersionComparison("2.8.0") <= torch_version < CommonVersionComparison("2.9.0"):
        # 2.8.0 <= torch < 2.9.0: default cu129
        if cuda_support_version < CommonVersionComparison("129"):
            if cuda_support_version >= CommonVersionComparison("128"):
                return "cu128"
            if cuda_support_version >= CommonVersionComparison("126"):
                return "cu126"
        return "cu129"
    if CommonVersionComparison("2.9.0") <= torch_version < CommonVersionComparison("2.12.0"):
        # 2.9.0 <= torch < 2.12.0: default cu130
        if cuda_support_version < CommonVersionComparison("130"):
            if cuda_support_version >= CommonVersionComparison("128"):
                return "cu128"
            if cuda_support_version >= CommonVersionComparison("126"):
                return "cu126"
        return "cu130"
    if CommonVersionComparison("2.12.0") <= torch_version < CommonVersionComparison("2.15.0"):
        # 2.12.0 <= torch < 2.15.0: default cu132
        if cuda_support_version < CommonVersionComparison("132"):
            if cuda_support_version >= CommonVersionComparison("130"):
                return "cu130"
            if cuda_support_version >= CommonVersionComparison("126"):
                return "cu126"
        return "cu132"
    if CommonVersionComparison("2.15.0") <= torch_version < CommonVersionComparison("2.16.0"):
        # 2.15.0 <= torch < 2.16.0: default cu132
        if cuda_support_version >= CommonVersionComparison("134"):
            return "cu134"
        return "cu132"
    if CommonVersionComparison("2.16.0") <= torch_version:
        # 2.16.0 <= torch: default cu132
        if cuda_support_version >= CommonVersionComparison("135"):
            return "cu135"
        if cuda_support_version >= CommonVersionComparison("134"):
            return "cu134"
        return "cu132"

    return "cu132"


def get_pytorch_mirror_type_rocm(
    torch_ver: str,
) -> PyTorchDeviceType:
    """获取 ROCm 类型的 PyTorch 镜像源类型

    Args:
        torch_ver (str): PyTorch 版本
    Returns:
        PyTorchDeviceType: ROCm 类型的 PyTorch 镜像源类型
    """
    torch_version = CommonVersionComparison(torch_ver)
    if sys.platform == "win32":
        # 使用 AMD 多架构 wheel 提供的 Windows 版本 PyTorch (2.8.0 <= torch)
        if torch_version < CommonVersionComparison("2.8.0"):
            return "all"
        return "rocm7"
    if torch_version < CommonVersionComparison("2.4.0"):
        # torch < 2.4.0
        return "all"
    if CommonVersionComparison("2.4.0") <= torch_version < CommonVersionComparison("2.5.0"):
        # 2.4.0 <= torch < 2.5.0
        return "rocm6.1"
    if CommonVersionComparison("2.5.0") <= torch_version < CommonVersionComparison("2.6.0"):
        # 2.5.0 <= torch < 2.6.0
        return "rocm6.2"
    if CommonVersionComparison("2.6.0") <= torch_version < CommonVersionComparison("2.7.0"):
        # 2.6.0 <= torch < 2.7.0
        return "rocm6.2.4"
    if CommonVersionComparison("2.7.0") <= torch_version < CommonVersionComparison("2.8.0"):
        # 2.7.0 <= torch < 2.8.0
        return "rocm6.3"
    if CommonVersionComparison("2.8.0") <= torch_version < CommonVersionComparison("2.10.0"):
        # 2.8.0 <= torch < 2.10.0
        return "rocm6.4"
    if CommonVersionComparison("2.10.0") <= torch_version < CommonVersionComparison("2.12.0"):
        # 2.10.0 <= torch < 2.12.0
        return "rocm7.1"
    if CommonVersionComparison("2.12.0") <= torch_version < CommonVersionComparison("2.15.0"):
        # 2.12.0 <= torch < 2.15.0
        return "rocm7.2"
    if CommonVersionComparison("2.15.0") <= torch_version < CommonVersionComparison("2.16.0"):
        # 2.15.0 <= torch < 2.16.0
        return "rocm7.14"
    if CommonVersionComparison("2.16.0") <= torch_version:
        # 2.16.0 <= torch
        return "rocm10.2"

    return "rocm10.2"


def get_pytorch_mirror_type_ipex(
    torch_ver: str,
) -> PyTorchDeviceType:
    """获取 IPEX 类型的 PyTorch 镜像源类型

    Args:
        torch_ver (str): PyTorch 版本
    Returns:
        PyTorchDeviceType: IPEX 类型的 PyTorch 镜像源类型
    """
    torch_version = CommonVersionComparison(torch_ver)
    if torch_version < CommonVersionComparison("2.0.0"):
        # torch < 2.0.0
        return "all"
    if torch_version == CommonVersionComparison("2.0.0"):
        # torch == 2.0.0
        return "ipex_legacy_arc"
    if CommonVersionComparison("2.0.0") < torch_version < CommonVersionComparison("2.1.0"):
        # 2.0.0 < torch < 2.1.0
        return "all"
    if torch_version == CommonVersionComparison("2.1.0"):
        # torch == 2.1.0
        return "ipex_legacy_arc"
    if torch_version >= CommonVersionComparison("2.6.0"):
        # torch >= 2.6.0
        return "xpu"

    return "xpu"


def get_pytorch_mirror_type_cpu(
    torch_ver: str,
) -> PyTorchDeviceType:
    """获取 CPU 类型的 PyTorch 镜像源类型

    Args:
        torch_ver (str): PyTorch 版本
    Returns:
        PyTorchDeviceType: CPU 类型的 PyTorch 镜像源类型
    """
    _ = torch_ver
    return "cpu"


def get_pytorch_mirror_type(
    torch_ver: str,
    device_type: PyTorchDeviceTypeCategory,
) -> PyTorchDeviceType:
    """获取 PyTorch 镜像源类型

    Args:
        torch_ver (str): PyTorch 版本号
        device_type (PyTorchDeviceTypeCategory): 显卡类型
    Returns:
        PyTorchDeviceType: PyTorch 镜像源类型
    """
    if device_type == "cuda":
        return get_pytorch_mirror_type_cuda(torch_ver)

    if device_type == "rocm":
        return get_pytorch_mirror_type_rocm(torch_ver)

    if device_type == "xpu":
        return get_pytorch_mirror_type_ipex(torch_ver)

    if device_type == "mps":
        return "all"

    if device_type == "cpu":
        return get_pytorch_mirror_type_cpu(torch_ver)

    return "all"


def get_env_pytorch_type() -> PyTorchDeviceTypeCategory:
    """获取当前环境中 PyTorch 版本号对应的类型

    Returns:
        PyTorchDeviceTypeCategory: PyTorch 类型 (cuda, rocm, xpu, mps, cpu)
    """
    torch_ipex_legacy_ver_list = [
        "2.0.0a0+gite9ebda2",
        "2.1.0a0+git7bcf7da",
        "2.1.0a0+cxx11.abi",
        "2.0.1a0",
        "2.1.0.post0",
    ]
    torch_data = load_source_directly("torch.version") or {}
    torch_ver = torch_data.get("__version__")
    if torch_ver is None:
        return "cuda"

    torch_type = torch_ver.split("+")[-1]

    if torch_ver in torch_ipex_legacy_ver_list:
        return "xpu"

    if "cu" in torch_type:
        return "cuda"

    if "rocm" in torch_type:
        return "rocm"

    if "xpu" in torch_type:
        return "xpu"

    if "cpu" in torch_type:
        return "cpu"

    if sys.platform == "darwin":
        return "mps"

    return "cuda"


def get_pytorch_mirror(
    dtype: PyTorchDeviceType,
    use_cn_mirror: bool = False,
) -> PyTorchMirrorInfo:
    """根据 PyTorch 类型获取对应的 PyTorch 镜像源

    Args:
        dtype (PyTorchDeviceType):
            PyTorch 支持的设备类型
        use_cn_mirror (bool):
            是否使用国内镜像源

    Returns:
        PyTorchMirrorInfo:
            PyTorch 镜像源信息

    Raises:
        ValueError:
            未找到对应的 PyTorch 镜像源时
    """
    dtype = resolve_pytorch_device_type(dtype)
    url = PYTORCH_MIRROR_NJU_DICT.get(dtype) if use_cn_mirror else PYTORCH_MIRROR_DICT.get(dtype)

    if url is None:
        url = PYTORCH_ROCM_MIRROR_DICT.get(dtype)

    if url is None:
        raise ValueError(f"未找到 '{dtype}' 对应的 PyTorch 镜像源")

    return url
