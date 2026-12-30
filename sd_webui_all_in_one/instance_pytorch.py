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


def catalog(mode: Mode, package: str | None = None, extras: tuple[str, ...] = ()) -> dict[str, Any]:
    """返回标准管理目录；设备类别模式不会执行 InvokeAI 的重装钩子。

    Args:
        mode: 按构建名（build）或设备类别（device）选择。
        package: 提供依赖约束的实例主包名，省略时不限制。
        extras: 参与依赖解析的可选功能集合。

    Returns:
        包含候选项、支持状态与推荐项的管理目录。

    Raises:
        ValueError: 选型模式无效或主包未声明有效的 torch 依赖。
    """
    if mode not in ("build", "device"):
        raise ValueError(f"Unknown PyTorch mode: {mode}")
    data = pytorch_catalog(mode)
    requirements = constraints(package, extras)
    candidates = compatible(requirements)
    names = {info["name"] for info in candidates}
    detected = auto_detect_available_pytorch_type() if mode == "device" else None
    for item in data["items"]:
        if mode == "device":
            choice = find_pytorch_info_for_torch_requirement(item["device_category"], [], detected, candidates=candidates) if candidates else None
            item["supported"] = choice is not None
            if choice:
                item["description"] = choice["name"]
        else:
            item["supported"] = item["name"] in names
        if not item["supported"]:
            item["recommended"] = False
            item["details"]["reason"] = "No compatible build for this environment and package"
    if mode == "build":
        try:
            auto = resolve(mode, None, requirements)
        except (ValueError, RuntimeError):
            auto = None
        for item in data["items"]:
            item["recommended"] = bool(auto and item["name"] == auto["name"] and item["supported"])
    recommended = next((item for item in data["items"] if item["recommended"]), None)
    data["automatic_selection_available"] = bool(recommended)
    if recommended:
        data["automatic_selection_preview"]["selection_id"] = recommended["id"]
    else:
        data["automatic_selection_preview"] = None
    return data


def constraints(package: str | None, extras: tuple[str, ...]) -> tuple[Requirement, ...]:
    """从目标实例主包提取有效依赖。

    Args:
        package: 提供依赖约束的实例主包名，省略时不限制。
        extras: 参与依赖解析的可选功能集合。

    Returns:
        生效的组件依赖，未指定主包时返回空元组。

    Raises:
        ValueError: 指定的主包未声明有效的 torch 依赖。
    """
    from sd_webui_all_in_one.instance_packages import InstancePackages

    if not package:
        return ()
    active = InstancePackages.metadata(package).requirements(extras)
    result = tuple(item for item in active if item.normalized_name in {"torch", "torchvision", "torchaudio", "xformers"})
    if not any(item.normalized_name == "torch" for item in result):
        raise ValueError(f"{package} has no active torch dependency")
    return result


def inspect() -> dict[str, str | None]:
    """从实例元数据读取版本，不加载动态库。

    Returns:
        各组件的已安装版本，未安装时为 None。
    """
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


def compatible(requirements: tuple[Requirement, ...]) -> list[PyTorchVersionInfo]:
    """筛选平台可用且符合主包约束的构建。

    Args:
        requirements: 主包对 PyTorch 及关联组件的有效约束。

    Returns:
        满足全部约束的候选构建。
    """
    candidates = []
    for info in export_pytorch_list():
        if not info["supported"]:
            continue
        pins = _versions(info)
        if all(req.normalized_name in pins and not req.url and req.specifier.contains(pins[req.normalized_name]) for req in requirements):
            candidates.append(info)
    return candidates


def resolve(mode: Mode, selection: str | None = None, requirements: tuple[Requirement, ...] = ()) -> PyTorchVersionInfo:
    """指定构建名或设备类别。保留所有相关约束，不用首个版本号替代整个范围。

    Args:
        mode: 按构建名（build）或设备类别（device）选择。
        selection: 指定构建名或设备类别，省略时自动选择。
        requirements: 主包对 PyTorch 及关联组件的有效约束。

    Returns:
        符合指定条件的构建信息。

    Raises:
        ValueError: 没有可用的匹配构建。
    """
    candidates = compatible(requirements)
    if not candidates:
        raise ValueError(f"No compatible builds for {requirements}")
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
    """安装或修复选择的组合并核对实际版本与本地构建后缀。

    Args:
        info: 版本目录中选定的构建及其安装源。
        use_uv: 是否优先使用 uv 安装。
        use_pypi_mirror: 是否使用镜像源。
        force: 是否强制重装选定的构建。

    Returns:
        校验后的组件名和已安装版本，缺失组件的版本为 None。

    Raises:
        ValueError: 所选构建未固定 torch 版本。
        RuntimeError: 安装后的组件版本与目标不符。
    """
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
