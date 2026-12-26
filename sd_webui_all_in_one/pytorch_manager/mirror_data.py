"""PyTorch 镜像源数据"""

from sd_webui_all_in_one.pytorch_manager.types import (
    PYPI_EXTRA_INDEX_MIRROR_LICYK,
    PYPI_EXTRA_INDEX_MIRROR_LICYK_HF,
    PYPI_INDEX_MIRROR_OFFICIAL,
    PYPI_INDEX_MIRROR_TENCENT,
    PyTorchMirrorMap,
)


PYTORCH_MIRROR_DICT: PyTorchMirrorMap = {
    "all": ("https://download.pytorch.org/whl", "index_url"),
    "cpu": ("https://download.pytorch.org/whl/cpu", "index_url"),
    "directml": (PYPI_INDEX_MIRROR_OFFICIAL, "index_url"),
    "xpu": ("https://download.pytorch.org/whl/xpu", "index_url"),
    "ipex_legacy_arc": (PYPI_EXTRA_INDEX_MIRROR_LICYK_HF, "index_url"),
    "rocm3.7": ("https://download.pytorch.org/whl/rocm3.7", "index_url"),
    "rocm3.8": ("https://download.pytorch.org/whl/rocm3.8", "index_url"),
    "rocm3.10": ("https://download.pytorch.org/whl/rocm3.10", "index_url"),
    "rocm4.0.1": ("https://download.pytorch.org/whl/rocm4.0.1", "index_url"),
    "rocm4.1": ("https://download.pytorch.org/whl/rocm4.1", "index_url"),
    "rocm4.2": ("https://download.pytorch.org/whl/rocm4.2", "index_url"),
    "rocm4.3.1": ("https://download.pytorch.org/whl/rocm4.3.1", "index_url"),
    "rocm4.5.2": ("https://download.pytorch.org/whl/rocm4.5.2", "index_url"),
    "rocm5.0": ("https://download.pytorch.org/whl/rocm5.0", "index_url"),
    "rocm5.1.1": ("https://download.pytorch.org/whl/rocm5.1.1", "index_url"),
    "rocm5.2": ("https://download.pytorch.org/whl/rocm5.2", "index_url"),
    "rocm5.3": ("https://download.pytorch.org/whl/rocm5.3", "index_url"),
    "rocm5.4.2": ("https://download.pytorch.org/whl/rocm5.4.2", "index_url"),
    "rocm5.6": ("https://download.pytorch.org/whl/rocm5.6", "index_url"),
    "rocm5.7": ("https://download.pytorch.org/whl/rocm5.7", "index_url"),
    "rocm6.0": ("https://download.pytorch.org/whl/rocm6.0", "index_url"),
    "rocm6.1": ("https://download.pytorch.org/whl/rocm6.1", "index_url"),
    "rocm6.2": ("https://download.pytorch.org/whl/rocm6.2", "index_url"),
    "rocm6.2.4": ("https://download.pytorch.org/whl/rocm6.2.4", "index_url"),
    "rocm6.3": ("https://download.pytorch.org/whl/rocm6.3", "index_url"),
    "rocm6.4": ("https://download.pytorch.org/whl/rocm6.4", "index_url"),
    "rocm7.1": ("https://download.pytorch.org/whl/rocm7.1", "index_url"),
    "rocm7.14": ("https://download.pytorch.org/whl/rocm7.14", "index_url"),
    "rocm7.2": ("https://download.pytorch.org/whl/rocm7.2", "index_url"),
    "rocm10.0": ("https://download.pytorch.org/whl/rocm10.0", "index_url"),
    "rocm10.1": ("https://download.pytorch.org/whl/rocm10.1", "index_url"),
    "rocm10.2": ("https://download.pytorch.org/whl/rocm10.2", "index_url"),
    "cu75": ("https://download.pytorch.org/whl/cu75", "index_url"),
    "cu80": ("https://download.pytorch.org/whl/cu80", "index_url"),
    "cu90": ("https://download.pytorch.org/whl/cu90", "index_url"),
    "cu91": ("https://download.pytorch.org/whl/cu91", "index_url"),
    "cu92": ("https://download.pytorch.org/whl/cu92", "index_url"),
    "cu100": ("https://download.pytorch.org/whl/cu100", "index_url"),
    "cu101": ("https://download.pytorch.org/whl/cu101", "index_url"),
    "cu102": ("https://download.pytorch.org/whl/cu102", "index_url"),
    "cu110": ("https://download.pytorch.org/whl/cu110", "index_url"),
    "cu111": ("https://download.pytorch.org/whl/cu111", "index_url"),
    "cu113": ("https://download.pytorch.org/whl/cu113", "index_url"),
    "cu115": ("https://download.pytorch.org/whl/cu115", "index_url"),
    "cu116": ("https://download.pytorch.org/whl/cu116", "index_url"),
    "cu117": ("https://download.pytorch.org/whl/cu117", "index_url"),
    "cu118": ("https://download.pytorch.org/whl/cu118", "index_url"),
    "cu121": ("https://download.pytorch.org/whl/cu121", "index_url"),
    "cu124": ("https://download.pytorch.org/whl/cu124", "index_url"),
    "cu126": ("https://download.pytorch.org/whl/cu126", "index_url"),
    "cu128": ("https://download.pytorch.org/whl/cu128", "index_url"),
    "cu129": ("https://download.pytorch.org/whl/cu129", "index_url"),
    "cu130": ("https://download.pytorch.org/whl/cu130", "index_url"),
    "cu132": ("https://download.pytorch.org/whl/cu132", "index_url"),
    "cu134": ("https://download.pytorch.org/whl/cu134", "index_url"),
    "cu135": ("https://download.pytorch.org/whl/cu135", "index_url"),
}
"""PyTorch 镜像源字典"""

PYTORCH_MIRROR_NJU_DICT: PyTorchMirrorMap = {
    "all": (PYPI_INDEX_MIRROR_TENCENT, "index_url"),  # https://mirror.nju.edu.cn/pytorch/whl 暂时没法用
    "cpu": ("https://mirror.nju.edu.cn/pytorch/whl/cpu", "index_url"),
    "directml": (PYPI_INDEX_MIRROR_TENCENT, "index_url"),
    "xpu": ("https://mirror.nju.edu.cn/pytorch/whl/xpu", "index_url"),
    "ipex_legacy_arc": (PYPI_EXTRA_INDEX_MIRROR_LICYK, "index_url"),
    "rocm3.7": ("https://mirror.nju.edu.cn/pytorch/whl/rocm3.7", "index_url"),
    "rocm3.8": ("https://mirror.nju.edu.cn/pytorch/whl/rocm3.8", "index_url"),
    "rocm3.10": ("https://mirror.nju.edu.cn/pytorch/whl/rocm3.10", "index_url"),
    "rocm4.0.1": ("https://mirror.nju.edu.cn/pytorch/whl/rocm4.0.1", "index_url"),
    "rocm4.1": ("https://mirror.nju.edu.cn/pytorch/whl/rocm4.1", "index_url"),
    "rocm4.2": ("https://mirror.nju.edu.cn/pytorch/whl/rocm4.2", "index_url"),
    "rocm4.3.1": ("https://mirror.nju.edu.cn/pytorch/whl/rocm4.3.1", "index_url"),
    "rocm4.5.2": ("https://mirror.nju.edu.cn/pytorch/whl/rocm4.5.2", "index_url"),
    "rocm5.0": ("https://mirror.nju.edu.cn/pytorch/whl/rocm5.0", "index_url"),
    "rocm5.1.1": ("https://mirror.nju.edu.cn/pytorch/whl/rocm5.1.1", "index_url"),
    "rocm5.2": ("https://mirror.nju.edu.cn/pytorch/whl/rocm5.2", "index_url"),
    "rocm5.3": ("https://mirror.nju.edu.cn/pytorch/whl/rocm5.3", "index_url"),
    "rocm5.4.2": ("https://mirror.nju.edu.cn/pytorch/whl/rocm5.4.2", "index_url"),
    "rocm5.6": ("https://mirror.nju.edu.cn/pytorch/whl/rocm5.6", "index_url"),
    "rocm5.7": ("https://mirror.nju.edu.cn/pytorch/whl/rocm5.7", "index_url"),
    "rocm6.0": ("https://mirror.nju.edu.cn/pytorch/whl/rocm6.0", "index_url"),
    "rocm6.1": ("https://mirror.nju.edu.cn/pytorch/whl/rocm6.1", "index_url"),
    "rocm6.2": ("https://mirror.nju.edu.cn/pytorch/whl/rocm6.2", "index_url"),
    "rocm6.2.4": ("https://mirror.nju.edu.cn/pytorch/whl/rocm6.2.4", "index_url"),
    "rocm6.3": ("https://mirror.nju.edu.cn/pytorch/whl/rocm6.3", "index_url"),
    "rocm6.4": ("https://mirror.nju.edu.cn/pytorch/whl/rocm6.4", "index_url"),
    "rocm7.1": ("https://mirror.nju.edu.cn/pytorch/whl/rocm7.1", "index_url"),
    "rocm7.14": ("https://mirror.nju.edu.cn/pytorch/whl/rocm7.14", "index_url"),
    "rocm7.2": ("https://mirror.nju.edu.cn/pytorch/whl/rocm7.2", "index_url"),
    "rocm10.0": ("https://mirror.nju.edu.cn/pytorch/whl/rocm10.0", "index_url"),
    "rocm10.1": ("https://mirror.nju.edu.cn/pytorch/whl/rocm10.1", "index_url"),
    "rocm10.2": ("https://mirror.nju.edu.cn/pytorch/whl/rocm10.2", "index_url"),
    "cu75": ("https://mirror.nju.edu.cn/pytorch/whl/cu75", "index_url"),
    "cu80": ("https://mirror.nju.edu.cn/pytorch/whl/cu80", "index_url"),
    "cu90": ("https://mirror.nju.edu.cn/pytorch/whl/cu90", "index_url"),
    "cu91": ("https://mirror.nju.edu.cn/pytorch/whl/cu91", "index_url"),
    "cu92": ("https://mirror.nju.edu.cn/pytorch/whl/cu92", "index_url"),
    "cu100": ("https://mirror.nju.edu.cn/pytorch/whl/cu100", "index_url"),
    "cu101": ("https://mirror.nju.edu.cn/pytorch/whl/cu101", "index_url"),
    "cu102": ("https://mirror.nju.edu.cn/pytorch/whl/cu102", "index_url"),
    "cu110": ("https://mirror.nju.edu.cn/pytorch/whl/cu110", "index_url"),
    "cu111": ("https://mirror.nju.edu.cn/pytorch/whl/cu111", "index_url"),
    "cu113": ("https://mirror.nju.edu.cn/pytorch/whl/cu113", "index_url"),
    "cu115": ("https://mirror.nju.edu.cn/pytorch/whl/cu115", "index_url"),
    "cu116": ("https://mirror.nju.edu.cn/pytorch/whl/cu116", "index_url"),
    "cu117": ("https://mirror.nju.edu.cn/pytorch/whl/cu117", "index_url"),
    "cu118": ("https://mirror.nju.edu.cn/pytorch/whl/cu118", "index_url"),
    "cu121": ("https://mirror.nju.edu.cn/pytorch/whl/cu121", "index_url"),
    "cu124": ("https://mirror.nju.edu.cn/pytorch/whl/cu124", "index_url"),
    "cu126": ("https://mirror.nju.edu.cn/pytorch/whl/cu126", "index_url"),
    "cu128": ("https://mirror.nju.edu.cn/pytorch/whl/cu128", "index_url"),
    "cu129": ("https://mirror.nju.edu.cn/pytorch/whl/cu129", "index_url"),
    "cu130": ("https://mirror.nju.edu.cn/pytorch/whl/cu130", "index_url"),
    "cu132": ("https://mirror.nju.edu.cn/pytorch/whl/cu132", "index_url"),
    "cu134": ("https://mirror.nju.edu.cn/pytorch/whl/cu134", "index_url"),
    "cu135": ("https://mirror.nju.edu.cn/pytorch/whl/cu135", "index_url"),
}
"""PyTorch 国内镜像源 (NJU) 字典"""

PYTORCH_ROCM_MIRROR_DICT: PyTorchMirrorMap = {
    "rocm7": ("https://repo.amd.com/rocm/whl-multi-arch", "index_url"),
    "rocm10": ("https://stable.repo.amd.com/rocm/whl-next", "index_url"),
}
"""
PyTorch ROCm (AMD 多架构 wheel) 镜像源字典

- rocm7: ROCm 7, 提供 PyTorch 2.8.0 ~ 2.13.0
- rocm10: ROCm 10, 提供 PyTorch 2.11.0 ~ 2.15.0

本字典仅按 canonical 设备类型精确映射 URL; 版本线选择时的 AMD 多架构优先策略由
`rocm_policy` 与镜像选择器决定, 不要调整本字典与官方源字典的查询优先级。

参考:
- https://github.com/Comfy-Org/ComfyUI-Standalone-Environments
- https://rocm.docs.amd.com/projects/ai-ecosystem/en/latest/frameworks/pytorch/install.html?fam=all
"""
