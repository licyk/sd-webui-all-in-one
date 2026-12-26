"""硬件检测"""

import re
import json
import shutil
import sys
import subprocess
from typing import (
    TypedDict,
)

from sd_webui_all_in_one.config import (
    LOGGER_COLOR,
    LOGGER_LEVEL,
    LOGGER_NAME,
)
from sd_webui_all_in_one.logger import get_logger
from sd_webui_all_in_one.package_analyzer import CommonVersionComparison
from sd_webui_all_in_one.pytorch_manager.types import (
    PYTORCH_DEVICE_LIST,
    PyTorchDeviceType,
    PyTorchDeviceTypeCategory,
)


logger = get_logger(
    name=LOGGER_NAME,
    level=LOGGER_LEVEL,
    color=LOGGER_COLOR,
)

_DETECTION_OUTPUT_ERRORS = (ValueError, TypeError, KeyError, IndexError, AttributeError)
"""解析硬件检测工具输出时可能出现的异常 (工具输出格式与预期不符)"""


def _run_detection_command(
    cmd: list[str],
) -> str | None:
    """执行硬件检测命令并返回标准输出

    检测工具不存在是正常情况, 仅记录调试日志; 检测工具存在但执行失败时记录警告,
    避免驱动异常等问题被静默当作 "没有显卡".

    Args:
        cmd (list[str]):
            要执行的命令

    Returns:
        str | None:
            命令的标准输出, 执行失败时返回 None
    """
    try:
        return subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            text=True,
            errors="ignore",
            check=True,
        ).stdout
    except FileNotFoundError:
        logger.debug("未找到硬件检测工具: %s", cmd[0])
        return None
    except subprocess.CalledProcessError as e:
        logger.warning("执行硬件检测工具 %s 失败, 退出码: %s, 错误信息: %s", cmd[0], e.returncode, (e.stderr or "").strip())
        return None
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning("执行硬件检测工具 %s 失败: %s", cmd[0], e)
        return None


def get_cuda_comp_cap() -> float:
    """获取 CUDA 的计算能力

    当获取值失败时则返回 0.0

    Blackwell 消费级 GPU 应得到 12.0

    数据中心级 GPU 应得到 10.0

    参考:
    ```
    https://developer.nvidia.com/cuda-gpus
    https://en.wikipedia.org/wiki/CUDA
    ```

    Returns:
        float: CUDA 计算能力值
    """
    output = _run_detection_command(["nvidia-smi", "--query-gpu=compute_cap", "--format=noheader,csv"])
    if output is None:
        return 0.0
    try:
        return max(map(float, output.splitlines()))
    except ValueError as e:
        logger.warning("解析 nvidia-smi 输出的 CUDA 计算能力失败: %s", e)
        return 0.0


def get_cuda_version() -> float:
    """获取驱动支持的 CUDA 版本

    Returns:
        float: CUDA 支持的版本
    """
    output = _run_detection_command(["nvidia-smi", "-q"])
    if output is None:
        return 0.0
    match = re.search(r"CUDA Version\s+:\s+(\d+\.\d+)", output)
    if not match:
        match = re.search(r"CUDA UMD Version\s+:\s+(\d+\.\d+)", output)
    if match:
        return float(match.group(1))
    logger.warning("未能从 nvidia-smi 输出中解析到 CUDA 版本")
    return 0.0


class GPUDeviceInfo(TypedDict, total=False):
    """显卡信息"""

    Name: str
    """显卡名称"""

    AdapterCompatibility: str | None
    """显卡兼容能力 (类型)"""

    AdapterRAM: str | None
    """显卡显存大小"""

    DriverVersion: str | None
    """驱动版本"""


ROCM_MULTI_ARCH_PYTORCH_TYPE_LIST: list[PyTorchDeviceType] = ["rocm10", "rocm7"]
"""AMD GPU 可用的 AMD 多架构 wheel 类型列表 (Windows / Linux 通用), 首项为自动检测时的首选类型

- rocm10: ROCm 10 的 AMD TheRock 多架构 wheel (通过 [device-all] 额外依赖覆盖 gfx908 ~ gfx1250 等全部支持的架构)
- rocm7: ROCm 7 的 AMD TheRock 多架构 wheel

参考:
```
https://github.com/Comfy-Org/ComfyUI-Standalone-Environments
https://repo.amd.com/rocm/whl-multi-arch
https://stable.repo.amd.com/rocm/whl-next
```
"""

ROCM_LINUX_PYTORCH_TYPE_LIST: list[PyTorchDeviceType] = [*ROCM_MULTI_ARCH_PYTORCH_TYPE_LIST, "rocm7.2", "rocm10.1", "rocm10.2"]
"""Linux 上 AMD GPU 可用的 PyTorch ROCm 类型列表, 首项为自动检测时的首选类型

- rocm10 / rocm7: AMD TheRock 多架构 wheel
- rocm7.2: PyTorch 官方 ROCm wheel
- rocm10.1 / rocm10.2: PyTorch 官方 ROCm wheel (2.16.0 起)
"""


def normalize_gpu_name(
    name: str,
) -> str:
    """规范化 GPU 名称用于匹配

    Args:
        name (str):
            GPU 名称

    Returns:
        str:
            规范化后的 GPU 名称
    """
    return re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()


def _is_amd_vendor(
    vendor: str | None,
) -> bool:
    """检查厂商信息是否为 AMD

    Args:
        vendor (str | None):
            GPU 厂商信息

    Returns:
        bool:
            厂商信息为 AMD 时返回 True
    """
    if not vendor:
        return False
    normalized_vendor = vendor.casefold()
    return "advanced micro devices" in normalized_vendor or "amd" in normalized_vendor or "ati" in normalized_vendor


def _is_amd_gpu_info(
    gpu: GPUDeviceInfo,
) -> bool:
    """检查 GPU 信息是否为 AMD GPU

    Args:
        gpu (GPUDeviceInfo):
            GPU 信息

    Returns:
        bool:
            GPU 信息为 AMD GPU 时返回 True
    """
    name = gpu.get("Name") or ""
    normalized_name = normalize_gpu_name(name)
    if not _is_amd_vendor(gpu.get("AdapterCompatibility")):
        return False
    return "radeon" in normalized_name or "instinct" in normalized_name or re.search(r"\bmi\d{3}", normalized_name) is not None


def get_amd_rocm_pytorch_type_list() -> list[PyTorchDeviceType]:
    """获取当前平台上 AMD GPU 可用的 PyTorch ROCm 类型列表

    Returns:
        list[PyTorchDeviceType]:
            可用的 PyTorch ROCm 类型列表, 首项为首选类型; 当前平台不支持 ROCm 时返回空列表
    """
    if sys.platform == "win32":
        return list(ROCM_MULTI_ARCH_PYTORCH_TYPE_LIST)
    if sys.platform == "linux":
        return list(ROCM_LINUX_PYTORCH_TYPE_LIST)
    return []


def get_amd_rocm_pytorch_type() -> PyTorchDeviceType | None:
    """获取 AMD GPU 首选的 PyTorch ROCm 类型

    Returns:
        PyTorchDeviceType | None:
            首选的 PyTorch ROCm 类型, 当前平台不支持 ROCm 时返回 None
    """
    return next(iter(get_amd_rocm_pytorch_type_list()), None)


def get_windows_gpu_list() -> list[GPUDeviceInfo]:
    """获取 Windows 上的显卡列表

    Returns:
        list[GPUDeviceInfo]:
            显卡信息列表
    """
    cmd = ["powershell", "-NoLogo", "-NoProfile", "-Command", "Get-CimInstance Win32_VideoController | Select-Object Name, AdapterCompatibility, AdapterRAM, DriverVersion | ConvertTo-Json"]
    output = _run_detection_command(cmd)
    if output is None:
        return []

    try:
        gpus = json.loads(output)
        if isinstance(gpus, dict):
            gpus = [gpus]

        gpu_info: list[GPUDeviceInfo] = []
        for gpu in gpus:
            name = gpu.get("Name")
            if not isinstance(name, str) or not name:
                continue
            gpu_info.append(
                {
                    "Name": name,
                    "AdapterCompatibility": gpu.get("AdapterCompatibility", None),
                    "AdapterRAM": gpu.get("AdapterRAM", None),
                    "DriverVersion": gpu.get("DriverVersion", None),
                }
            )
        return gpu_info
    except _DETECTION_OUTPUT_ERRORS as e:
        logger.warning("解析 Windows 显卡信息失败: %s", e)
        return []


def get_lshw_gpus() -> list[GPUDeviceInfo]:
    """通过 lshw 获取 GPU 信息

    Returns:
        list[GPUDeviceInfo]:
            显卡信息列表
    """
    if not shutil.which("lshw"):
        return []

    output = _run_detection_command(["lshw", "-C", "display", "-json"])
    if output is None:
        return []

    try:
        data = json.loads(output)
        gpus = [data] if isinstance(data, dict) else data

        gpu_info: list[GPUDeviceInfo] = []
        for gpu in gpus:
            gpu_info.append(
                {
                    "Name": gpu.get("product"),
                    "AdapterCompatibility": gpu.get("vendor"),
                    "AdapterRAM": str(gpu.get("size")) if gpu.get("size") else None,
                    "DriverVersion": gpu.get("configuration", {}).get("driver"),
                }
            )
        return gpu_info
    except _DETECTION_OUTPUT_ERRORS as e:
        logger.warning("解析 lshw 显卡信息失败: %s", e)
        return []


def get_nvidia_smi_gpus() -> list[GPUDeviceInfo]:
    """通过 nvidia-smi 获取 NVIDIA 显卡精确信息

    Returns:
        list[GPUDeviceInfo]:
            显卡信息列表
    """
    if not shutil.which("nvidia-smi"):
        return []

    output = _run_detection_command(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"])
    if output is None:
        return []

    try:
        gpu_info: list[GPUDeviceInfo] = []
        for line in output.strip().splitlines():
            if not line:
                continue
            parts = [p.strip() for p in line.split(",")]
            gpu_info.append(
                {
                    "Name": parts[0],
                    "AdapterCompatibility": "NVIDIA",
                    "AdapterRAM": str(int(parts[1]) * 1024 * 1024) if parts[1].isdigit() else None,
                    "DriverVersion": parts[2],
                }
            )
        return gpu_info
    except _DETECTION_OUTPUT_ERRORS as e:
        logger.warning("解析 nvidia-smi 显卡信息失败: %s", e)
        return []


def get_lspci_gpus() -> list[GPUDeviceInfo]:
    """通过 lspci 获取显卡信息

    Returns:
        list[GPUDeviceInfo]:
            显卡信息列表
    """
    if not shutil.which("lspci"):
        return []

    output = _run_detection_command(["lspci", "-vmm", "-d", "::0300"])
    if output is None:
        return []

    try:
        gpu_info: list[GPUDeviceInfo] = []
        devices = output.strip().split("\n\n")
        for dev in devices:
            info = {line.split(":", 1)[0].strip(): line.split(":", 1)[1].strip() for line in dev.split("\n") if ":" in line}
            name = info.get("Device")
            if not name:
                continue
            gpu_info.append(
                {
                    "Name": name,
                    "AdapterCompatibility": info.get("Vendor"),
                    "AdapterRAM": None,
                    "DriverVersion": info.get("Driver"),
                }
            )
        return gpu_info
    except _DETECTION_OUTPUT_ERRORS as e:
        logger.warning("解析 lspci 显卡信息失败: %s", e)
        return []


def get_linux_gpu_list() -> list[GPUDeviceInfo]:
    """获取 Linux 上的显卡列表

    Returns:
        list[GPUDeviceInfo]:
            显卡信息列表
    """
    all_gpus: list[GPUDeviceInfo] = []

    all_gpus.extend(get_nvidia_smi_gpus())
    all_gpus.extend(get_lshw_gpus())
    all_gpus.extend(get_lspci_gpus())

    unique_gpus: dict[str, GPUDeviceInfo] = {}

    for gpu in all_gpus:
        name = gpu.get("Name")
        if not name:
            continue

        norm_name = name.strip().lower()

        if norm_name not in unique_gpus:
            unique_gpus[norm_name] = gpu
        else:
            existing = unique_gpus[norm_name]
            for key in ("AdapterCompatibility", "AdapterRAM", "DriverVersion"):
                if not existing.get(key) and gpu.get(key):
                    existing[key] = gpu[key]

    return list(unique_gpus.values())


def get_gpu_list() -> list[GPUDeviceInfo]:
    """获取当前平台上的 GPU 列表

    Returns:
        list[GPUDeviceInfo]:
            显卡信息列表
    """
    if sys.platform == "win32":
        return get_windows_gpu_list()
    elif sys.platform == "linux":
        return get_linux_gpu_list()
    else:
        return []


def has_gpus(
    gpu_list: list[GPUDeviceInfo],
) -> bool:
    """检测 GPU 列表中是否包含可用的显卡

    Args:
        gpu_list (list[GPUDeviceInfo]):
            GPU 列表

    Returns:
        bool:
            当列表中存在可用显卡时则返回 True
    """
    return any(x for x in gpu_list if "Intel" in (x.get("AdapterCompatibility") or "") or "NVIDIA" in (x.get("AdapterCompatibility") or "") or _is_amd_vendor(x.get("AdapterCompatibility")))


def has_nvidia_gpu(
    gpu_list: list[GPUDeviceInfo],
) -> bool:
    """检测 GPU 列表中是否包含可用的 NVIDIA 显卡

    Args:
        gpu_list (list[GPUDeviceInfo]):
            GPU 列表

    Returns:
        bool:
            当列表中存在可用的 NVIDIA 显卡时则返回 True
    """
    return any(
        x
        for x in gpu_list
        if "NVIDIA" in (x.get("AdapterCompatibility") or "")
        and ((x.get("Name") or "").startswith("NVIDIA") or (x.get("Name") or "").startswith("GeForce") or (x.get("Name") or "").startswith("Tesla") or (x.get("Name") or "").startswith("Quadro"))
    )


def has_intel_xpu(
    gpu_list: list[GPUDeviceInfo],
) -> bool:
    """检测 GPU 列表中是否包含可用的 Intel 显卡

    Args:
        gpu_list (list[GPUDeviceInfo]):
            GPU 列表

    Returns:
        bool:
            当列表中存在可用的 Intel 显卡时则返回 True
    """
    return any(
        x for x in gpu_list if "Intel" in (x.get("AdapterCompatibility") or "") and ((x.get("Name") or "").startswith("Intel(R) Arc") or (x.get("Name") or "").startswith("Intel(R) Core Ultra"))
    )


def has_amd_gpu(
    gpu_list: list[GPUDeviceInfo],
) -> bool:
    """检测 GPU 列表中是否包含可用的 AMD 显卡

    Args:
        gpu_list (list[GPUDeviceInfo]):
            GPU 列表

    Returns:
        bool:
            当列表中存在可用的 AMD 显卡时则返回 True
    """
    return any(_is_amd_gpu_info(x) for x in gpu_list)


def get_available_pytorch_device_type(
    gpu_list: list[GPUDeviceInfo] | None = None,
) -> list[PyTorchDeviceType]:
    """获取当前设备上可用的 PyTorch 设备类型

    Args:
        gpu_list (list[GPUDeviceInfo] | None):
            GPU 列表, 为 None 时自动获取当前平台上的 GPU 列表

    Returns:
        list[PyTorchDeviceType]:
            可用的 PyTorch 设备类型列表
    """
    if gpu_list is None:
        gpu_list = get_gpu_list()
    cuda_comp_cap = get_cuda_comp_cap()
    cuda_support_ver = get_cuda_version()
    device_list: list[PyTorchDeviceType] = ["all"]
    if sys.platform != "darwin":
        device_list.append("cpu")

    gpu_available = has_gpus(gpu_list)
    nvidia_gpu_available = has_nvidia_gpu(gpu_list)
    intel_xpu_available = has_intel_xpu(gpu_list)
    amd_gpu_available = has_amd_gpu(gpu_list)

    if gpu_available and sys.platform == "win32":
        device_list.append("directml")

    if nvidia_gpu_available:
        if CommonVersionComparison(cuda_comp_cap) >= CommonVersionComparison("10.0"):
            # RTX 50xx
            for ver in PYTORCH_DEVICE_LIST:
                if not ver.startswith("cu"):
                    continue

                if CommonVersionComparison(ver.removeprefix("cu")) >= CommonVersionComparison(str(int(12.8 * 10))):
                    device_list.append(ver)
        else:
            for ver in PYTORCH_DEVICE_LIST:
                if not ver.startswith("cu"):
                    continue

                if CommonVersionComparison(ver.removeprefix("cu")) <= CommonVersionComparison(str(int(cuda_support_ver * 10))):
                    device_list.append(ver)

    if intel_xpu_available:
        device_list.append("xpu")
        device_list.append("ipex_legacy_arc")

    if amd_gpu_available:
        device_list.extend(get_amd_rocm_pytorch_type_list())

    return device_list


def auto_detect_available_pytorch_type(
    gpu_list: list[GPUDeviceInfo] | None = None,
) -> PyTorchDeviceType:
    """检测当前的设备并获取适配当前设备的 PyTorch 类型

    当设备上没有显卡, 或者显卡不受 PyTorch 支持 (如不支持 XPU 的 Intel 核显, CUDA 版本过低的 NVIDIA 显卡) 时返回 `cpu`,
    环境检查 (`check_torch_version_status`) 使用该结果判断 CPU 类型的 PyTorch 是否适合当前设备, 保证两者的判断标准一致。

    Args:
        gpu_list (list[GPUDeviceInfo] | None):
            GPU 列表, 为 None 时自动获取当前平台上的 GPU 列表

    Returns:
        PyTorchDeviceType:
            支持当前设备的 PyTorch 类型
    """
    if gpu_list is None:
        gpu_list = get_gpu_list()
    cuda_comp_cap = get_cuda_comp_cap()
    cuda_support_ver = get_cuda_version()

    gpu_available = has_gpus(gpu_list)
    nvidia_gpu_available = has_nvidia_gpu(gpu_list)
    intel_xpu_available = has_intel_xpu(gpu_list)
    amd_gpu_available = has_amd_gpu(gpu_list)

    if sys.platform == "darwin":
        return "all"

    if not gpu_available:
        return "cpu"

    if nvidia_gpu_available:
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("13.5"):
            return "cu135"
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("13.4"):
            return "cu134"
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("13.2"):
            return "cu132"
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("13.0"):
            return "cu130"
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("12.9"):
            return "cu129"
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("12.8"):
            return "cu128"
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("12.6"):
            return "cu126"
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("12.4"):
            return "cu124"
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("12.1"):
            return "cu121"
        if CommonVersionComparison(cuda_support_ver) >= CommonVersionComparison("11.8"):
            return "cu118"
        if CommonVersionComparison(cuda_comp_cap) >= CommonVersionComparison("10.0"):
            return "cu130"

    if intel_xpu_available:
        return "xpu"

    if amd_gpu_available:
        amd_pytorch_type = get_amd_rocm_pytorch_type()
        if amd_pytorch_type is not None:
            return amd_pytorch_type

    return "cpu"


def auto_detect_pytorch_device_category(
    gpu_list: list[GPUDeviceInfo] | None = None,
) -> PyTorchDeviceTypeCategory:
    """检测当前的设备并获取大致的 PyTorch 设备分类类型 (不带版本号)

    Args:
        gpu_list (list[GPUDeviceInfo] | None):
            GPU 列表, 为 None 时自动获取当前平台上的 GPU 列表

    Returns:
        PyTorchDeviceTypeCategory:
            支持当前设备的通用类型
    """
    if gpu_list is None:
        gpu_list = get_gpu_list()
    gpu_available = has_gpus(gpu_list)
    nvidia_gpu_available = has_nvidia_gpu(gpu_list)
    intel_xpu_available = has_intel_xpu(gpu_list)
    amd_gpu_available = has_amd_gpu(gpu_list)

    if sys.platform == "darwin":
        return "mps"

    if not gpu_available:
        return "cpu"

    if nvidia_gpu_available:
        return "cuda"

    if intel_xpu_available:
        return "xpu"

    if amd_gpu_available:
        return "rocm"

    return "cpu"
