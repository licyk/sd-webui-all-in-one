"""独立实例的 PyTorch 目录、选型和安装。只操作当前解释器。"""

from typing import Any, Literal, cast

from sd_webui_all_in_one.base_manager.base.pytorch import install_pytorch_build
from sd_webui_all_in_one.base_manager.library_catalog import pytorch_catalog
from sd_webui_all_in_one.package_analyzer import Requirement, get_package_version_from_library
from sd_webui_all_in_one.pytorch_manager import (
    PyTorchDeviceTypeCategory,
    PyTorchVersionInfo,
    auto_detect_available_pytorch_type,
    auto_detect_pytorch_device_category,
    export_pytorch_list,
    find_pytorch_info_for_torch_requirement,
    resolve_pytorch_selection,
)

Mode = Literal["build", "device"]


def catalog(mode: Mode) -> dict[str, Any]:
    """返回标准管理目录；设备类别模式不会执行 InvokeAI 的重装钩子。"""
    if mode not in ("build", "device"):
        raise ValueError(f"Unknown PyTorch mode: {mode}")
    return pytorch_catalog(mode)


def inspect() -> dict[str, str | None]:
    """从实例元数据读取版本，不加载动态库。"""
    return {name: get_package_version_from_library(name) for name in ("torch", "torchvision", "torchaudio", "xformers")}


def _versions(info: PyTorchVersionInfo) -> dict[str, str]:
    versions = {}
    for key in ("torch_ver", "xformers_ver"):
        for token in (info.get(key) or "").split():
            req = Requirement.try_parse(token)
            if req:
                for spec in req.specifier:
                    if spec.operator == "==":
                        versions[req.normalized_name] = spec.version
    return versions


def resolve(mode: Mode, selection: str | None = None, requirements: tuple[Requirement, ...] = ()) -> PyTorchVersionInfo:
    """指定构建名或设备类别。保留所有相关约束，不用首个版本号替代整个范围。"""
    candidates = []
    for info in export_pytorch_list():
        if not info["supported"]:
            continue
        pins = _versions(info)
        if all(req.normalized_name in pins and not req.url and req.specifier.contains(pins[req.normalized_name]) for req in requirements):
            candidates.append(info)
    if mode == "build":
        if selection:
            for info in candidates:
                if info["name"] == selection:
                    return info
        else:
            return resolve_pytorch_selection(auto_detect_available_pytorch_type(), pytorch_list=candidates)
    elif mode == "device":
        device = cast(PyTorchDeviceTypeCategory, selection or auto_detect_pytorch_device_category())
        info = find_pytorch_info_for_torch_requirement(device, [], auto_detect_available_pytorch_type(), candidates=candidates)
        if info:
            return info
    raise ValueError(f"No compatible PyTorch build for {mode} {selection}: {', '.join(map(str, requirements))}")


def install(info: PyTorchVersionInfo, *, use_uv: bool, use_pypi_mirror: bool, force: bool = False) -> dict[str, str | None]:
    """安装或修复选择的组合并核对实际版本与本地构建后缀。"""
    pins = _versions(info)
    if "torch" not in pins:
        raise ValueError("Missing torch pin")

    def mismatches(actual: dict[str, str | None]) -> list[str]:
        return [name for name, pin in pins.items() if not actual.get(name) or not Requirement.parse(f"{name}=={pin}").specifier.contains(actual[name] or "")]

    if force or mismatches(inspect()):
        install_pytorch_build(info, use_pypi_mirror, use_uv, force)
    actual = inspect()
    failed = mismatches(actual)
    if failed:
        raise RuntimeError(f"PyTorch build verification failed: {failed}, expected {pins}, installed {actual}")
    return actual
