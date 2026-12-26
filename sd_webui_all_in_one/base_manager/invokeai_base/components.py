"""Implementation grouped from the former ``invokeai_base.py`` module."""

from __future__ import annotations

import importlib
import importlib.metadata
import os
import sys
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from typing import (
    Generator,
    cast,
)
from pathlib import Path
from sd_webui_all_in_one.ansi_color import ANSIColor
from sd_webui_all_in_one.base_manager.base import (
    prepare_pytorch_install_info,
    install_pytorch_with_fallback,
    uninstall_stale_pytorch_packages,
)
from sd_webui_all_in_one.cmd import run_cmd
from sd_webui_all_in_one.downloader import (
    DownloadToolType,
    download_file,
)
from sd_webui_all_in_one.file_manager import (
    copy_files,
)
from sd_webui_all_in_one.mirror_manager import (
    get_pypi_mirror_config,
)
from sd_webui_all_in_one.pkg_manager import (
    install_pytorch,
    pip_install,
)
from sd_webui_all_in_one.package_analyzer import (
    Requirement,
    Version,
    default_environment,
    get_package_version_from_library,
)
from sd_webui_all_in_one.pytorch_manager import (
    add_pytorch_package_extras,
    auto_detect_available_pytorch_type,
    auto_detect_pytorch_device_category,
    find_latest_pytorch_info,
    find_pytorch_info_for_torch_requirement,
    get_pytorch_mirror_type,
    has_pytorch_xformers_support,
    normalize_pytorch_version_suffix,
    PYTORCH_DEVICE_CATEGORY_LIST,
    PyTorchDeviceType,
    PyTorchDeviceTypeCategory,
    PyTorchVersionInfo,
)
from sd_webui_all_in_one.pytorch_manager.rocm_policy import (
    get_pytorch_entry_torch_version,
    is_multi_arch_rocm_dtype,
    is_official_rocm_dtype,
)
from sd_webui_all_in_one.base_manager.launch_arguments import (
    HelpCommand,
    LaunchArgumentDiscoveryContext,
)
from sd_webui_all_in_one.utils import print_divider

from sd_webui_all_in_one.base_manager.invokeai_base.shared import logger


@contextmanager
def _temporary_invokeai_root(
    invokeai_path: Path | None,
) -> Generator[None, None, None]:
    """临时指定 InvokeAI 根目录"""
    if invokeai_path is None:
        yield
        return

    old_root = os.environ.get("INVOKEAI_ROOT")
    os.environ["INVOKEAI_ROOT"] = Path(invokeai_path).as_posix()
    try:
        yield
    finally:
        if old_root is None:
            os.environ.pop("INVOKEAI_ROOT", None)
        else:
            os.environ["INVOKEAI_ROOT"] = old_root


def _invokeai_help_command(
    context: LaunchArgumentDiscoveryContext,
) -> HelpCommand:
    """构建 InvokeAI 参数解析器的 ``--help`` 等价命令。"""
    version = get_package_version_from_library("invokeai") or "unavailable"
    code = "from invokeai.frontend.cli.arg_parser import _parser; _parser.print_help()"
    env = os.environ.copy()
    env["INVOKEAI_ROOT"] = str(context.webui_path)
    return HelpCommand(
        [str(context.python_executable), "-c", code],
        f"invokeai.frontend.cli.arg_parser:_parser:{version}",
        env,
    )


def resolve_pytorch_install_target_for_ivnokeai(
    device_type: PyTorchDeviceTypeCategory,
) -> tuple[PyTorchDeviceType, PyTorchVersionInfo | None]:
    """获取 InvokeAI 安装 PyTorch 所需的 PyTorch 镜像源类型和选中的版本表条目

    优先根据 PyTorch 版本表 (PYTORCH_DOWNLOAD_DICT) 进行判断: 在当前设备支持的版本组合中,
    选择 torch 版本满足 InvokeAI 依赖约束的最佳组合 (优先自动检测到的设备类型, 其次更新的 torch 版本),
    并使用该组合的设备类型。版本表中没有满足条件的组合时, 回退到根据 InvokeAI 依赖的 PyTorch 版本进行推断。

    Args:
        device_type (PyTorchDeviceTypeCategory):
            显卡设备类型

    Returns:
        tuple[PyTorchDeviceType, PyTorchVersionInfo | None]:
            PyTorch 镜像源类型和选中的版本表条目; 回退推断或版本表无匹配条目时条目为 None
    """
    from sd_webui_all_in_one.base_manager.invokeai_base.lifecycle import (
        get_invokeai_require_torch_version,
        get_invokeai_torch_version_specs,
    )

    torch_specs = get_invokeai_torch_version_specs()
    if torch_specs is not None:
        pytorch_info = find_pytorch_info_for_torch_requirement(
            device_category=device_type,
            torch_specs=torch_specs,
            preferred_dtype=auto_detect_available_pytorch_type(),
        )
        if pytorch_info is not None:
            logger.debug("根据 PyTorch 版本表选择 InvokeAI 使用的 PyTorch 版本组合: %s", pytorch_info["name"])
            return pytorch_info["dtype"], pytorch_info

    if device_type == "rocm":
        detected_dtype = auto_detect_available_pytorch_type()
        if is_multi_arch_rocm_dtype(detected_dtype):
            logger.debug("回退选择自动检测到的 AMD 多架构 PyTorch 镜像源类型: %s", detected_dtype)
            return detected_dtype, None

    torch_ver = get_invokeai_require_torch_version()
    return get_pytorch_mirror_type(torch_ver=torch_ver, device_type=device_type), None


def get_pytorch_mirror_type_for_ivnokeai(
    device_type: PyTorchDeviceTypeCategory,
) -> PyTorchDeviceType:
    """获取 InvokeAI 安装 PyTorch 所需的 PyTorch 镜像源类型

    Args:
        device_type (PyTorchDeviceTypeCategory):
            显卡设备类型

    Returns:
        PyTorchDeviceType:
            PyTorch 镜像源类型
    """
    dtype, _ = resolve_pytorch_install_target_for_ivnokeai(device_type)
    return dtype


def _applicable_requirements(
    package_names: tuple[str, ...],
) -> dict[str, list[str]]:
    """按环境标记筛选 InvokeAI 元数据中指定软件包的依赖声明

    依赖声明中的环境标记 (PEP 508) 必须逐条求值后才能使用: 同一软件包可能有多条按平台
    或按 extra 区分的分支, 例如

    ```
    torchvision==0.29.0+cu134; sys_platform == "win32" and platform_machine == "ARM64"
    torchvision
    torchvision==0.28.0+cu130; (...) and extra == "cuda"
    ```

    直接丢弃标记 (例如 `require.split(";")[0]`) 会把 Windows ARM64 专用的版本固定当成
    所有平台的约束, 导致安装器在别的平台上找不到对应发行包.

    含 `extra` 的声明只有在请求了对应 extra 时才生效, 本函数的调用方都不请求 extra,
    因此这类分支会被丢弃; 其余分支保留上游声明的原始版本约束, 由安装器合并求解.

    Args:
        package_names (tuple[str, ...]):
            需要收集的软件包名 (已规范化)

    Returns:
        dict[str, list[str]]:
            软件包名到依赖声明列表的映射, 顺序与传入的 `package_names` 一致;
            没有适用的声明时对应列表为空
    """
    found: dict[str, list[str]] = {name: [] for name in package_names}
    environment = default_environment()

    try:
        invokeai_requires = importlib.metadata.requires("invokeai") or []
    except importlib.metadata.PackageNotFoundError:
        return found

    for require in invokeai_requires:
        requirement = Requirement.try_parse(require)
        if requirement is None or requirement.url is not None:
            continue

        package_name = requirement.normalized_name
        if package_name not in found:
            continue

        if requirement.marker is not None:
            # 只要标记里出现 extra, 就说明该分支依赖对应 extra 被请求
            if requirement.marker.extra_names():
                continue
            if not requirement.applies_to(environment):
                continue

        declaration = f"{requirement.name}{requirement.specifier}".strip()
        if declaration not in found[package_name]:
            found[package_name].append(declaration)

    return found


def get_pytorch_for_invokeai() -> str:
    """获取 InvokeAI 所依赖的 PyTorch 包版本声明

    只保留环境标记在当前环境下成立的声明, 并保留上游声明的原始版本约束 (例如 `torch<3.0,>=2.7.0`).
    同名声明可能有多条分支 (按平台和 extra 区分), 未请求的 extra 分支会被丢弃,
    剩余分支的约束全部保留, 交由安装器合并求解.

    Returns:
        str:
            PyTorch 包版本声明
    """
    declarations = _applicable_requirements(("torch", "torchvision", "torchaudio"))
    return " ".join(declaration for names in declarations.values() for declaration in names)


def get_xformers_for_invokeai() -> str:
    """获取 InvokeAI 所依赖的 xFormers 包版本声明

    只保留环境标记在当前环境下成立的声明. 未请求 `xformers` extra 时 InvokeAI 不声明 xFormers,
    此时返回空字符串, 由调用方回退到 PyTorch 版本表.

    Returns:
        str: xFormers 包版本声明
    """
    declarations = _applicable_requirements(("xformers",))
    return " ".join(declaration for names in declarations.values() for declaration in names)


def _ensure_invokeai_package_installed(
    use_uv: bool = True,
    custom_env: dict[str, str] | None = None,
) -> None:
    """确保 InvokeAI 核心包已安装"""
    if get_package_version_from_library("invokeai") is not None:
        logger.info("检测到 InvokeAI 核心包已安装")
        return

    logger.info("未检测到 InvokeAI 核心包, 使用 --no-deps 安装 InvokeAI")
    pip_install(
        "invokeai",
        "--no-deps",
        use_uv=use_uv,
        custom_env=custom_env,
    )


def sync_invokeai_component(
    device_type: PyTorchDeviceTypeCategory | None = None,
    upgrade: bool = False,
    use_pypi_mirror: bool = False,
    use_uv: bool = True,
    force_reinstall_pytorch: bool = False,
) -> None:
    """同步 InvokeAI 组件

    Args:
        device_type (PyTorchDeviceTypeCategory | None):
            显卡设备类型
        upgrade (bool):
            是否将已安装的 PyTorch / xFormers 升级到镜像源中满足 InvokeAI 依赖约束的最新版本
        use_pypi_mirror (bool):
            是否使用国内 PyPI 镜像
        use_uv (bool):
            是否使用 uv 安装 Python 软件包
        force_reinstall_pytorch (bool):
            是否使用 `--force-reinstall` 参数强制重装 PyTorch / xFormers

    Raises:
        RuntimeError:
            同步 InvokeAI 组件发生错误时
    """
    logger.info("获取 InvokeAI 安装配置")

    # 获取 InvokeAI 和 InvokeAI 所需的 PyTorch 的版本
    invokeai_ver = get_package_version_from_library("invokeai")
    if invokeai_ver is None:
        raise RuntimeError("未找到已安装的 InvokeAI 或其版本信息已损坏, 无法同步 InvokeAI 组件")
    from sd_webui_all_in_one.base_manager.invokeai_base.lifecycle import get_invokeai_require_torch_version

    torch_ver = get_invokeai_require_torch_version()

    # 配置安装 PyTorch 的镜像源
    if device_type is None:
        device_type = auto_detect_pytorch_device_category()

    pytorch_mirror_type, pytorch_info = resolve_pytorch_install_target_for_ivnokeai(device_type)

    # 配置安装 PyTorch 所需的包版本声明 (按 PyTorch 版本表补充所需的 extras, 如 AMD 多架构 wheel 的 device-all)
    pytorch_package_source = get_pytorch_for_invokeai()
    auto_migrate_rocm = False
    skip_selected_pin = False
    installed_torch_version = get_package_version_from_library("torch")
    if pytorch_info is not None and pytorch_mirror_type.startswith("rocm") and pytorch_info.get("torch_ver"):
        if (
            installed_torch_version
            and "+" in installed_torch_version
            and is_official_rocm_dtype(installed_torch_version.partition("+")[2].strip().casefold())
            and is_multi_arch_rocm_dtype(pytorch_mirror_type)
        ):
            installed_ver = Version.try_parse(installed_torch_version)
            target_torch_ver = get_pytorch_entry_torch_version(pytorch_info)
            if installed_ver is not None and target_torch_ver is not None:
                if target_torch_ver.without_local() >= installed_ver.without_local():
                    auto_migrate_rocm = True
                    logger.info("检测到 PyTorch 官方 ROCm wheel, 将自动迁移到 AMD 多架构 ROCm: %s -> %s", installed_torch_version, pytorch_info["name"])
                else:
                    installed_suffix = installed_torch_version.partition("+")[2].strip().casefold()
                    installed_official_dtype = normalize_pytorch_version_suffix(installed_suffix)
                    official_info = None
                    if installed_official_dtype is not None and is_official_rocm_dtype(installed_official_dtype):
                        try:
                            official_info = find_latest_pytorch_info(installed_official_dtype)
                        except ValueError:
                            official_info = None
                    if official_info is not None and installed_official_dtype is not None:
                        logger.info("跳过迁移到较低版本的 AMD 多架构 ROCm 以避免降级: %s -> %s, 保持官方 ROCm 源: %s", installed_torch_version, pytorch_info["name"], official_info["name"])
                        pytorch_mirror_type = installed_official_dtype
                        pytorch_info = official_info
                    else:
                        skip_selected_pin = True
                        logger.info("跳过迁移到较低版本的 AMD 多架构 ROCm 以避免降级: %s -> %s", installed_torch_version, pytorch_info["name"])
    if pytorch_info is not None and pytorch_mirror_type.startswith("rocm") and pytorch_info.get("torch_ver") and not skip_selected_pin:
        pytorch_package_source = pytorch_info["torch_ver"] or pytorch_package_source
    pytorch_package = add_pytorch_package_extras(pytorch_package_source, pytorch_mirror_type, pytorch_info=pytorch_info)
    xformers_package = get_xformers_for_invokeai()
    effective_upgrade = upgrade or auto_migrate_rocm
    upgrade_args = ["--upgrade"] if effective_upgrade else []
    force_reinstall_args = ["--force-reinstall"] if force_reinstall_pytorch else []
    torch_with_xformers = " ".join(pytorch_package.split() + xformers_package.split() + upgrade_args + force_reinstall_args)
    torch_without_xformers = " ".join(pytorch_package.split() + upgrade_args)

    _, _, custom_env_pytorch = prepare_pytorch_install_info(
        pytorch_mirror_type=pytorch_mirror_type,
        custom_pytorch_package=f"torch=={torch_ver}",
        use_cn_mirror=use_pypi_mirror,
    )

    # 准备安装依赖的 PyPI 镜像源
    custom_env = get_pypi_mirror_config(use_pypi_mirror)

    logger.debug("InvokeAI 所需的 PyTorch 版本: %s", torch_ver)
    logger.debug("InvokeAI 使用的 PyTorch 镜像源类型: %s", pytorch_mirror_type)
    logger.debug("安装的 PyTorch: %s", pytorch_package)
    logger.debug("安装的 xFormers: %s", xformers_package)

    def _remove_stale_xformers() -> None:
        if effective_upgrade and get_package_version_from_library("xformers") is not None:
            # 升级 PyTorch 后旧版 xFormers 与新版 PyTorch 不兼容, 需要卸载
            logger.warning("未安装与新版 PyTorch 匹配的 xFormers, 卸载旧版 xFormers 以避免不兼容")
            run_cmd([Path(sys.executable).as_posix(), "-m", "pip", "uninstall", "xformers", "-y"])

    def _remove_stale_pytorch_packages(
        *installed_packages: str,
    ) -> None:
        if force_reinstall_pytorch:
            uninstall_stale_pytorch_packages(*installed_packages)

    try:
        logger.info("同步 PyTorch 组件中")
        # PyTorch 版本表中没有该类型的 xFormers 版本组合时 (如 AMD 多架构 wheel), 镜像源中也没有匹配的 xFormers,
        # 此时若继续安装 xFormers, 可能会从 PyPI 获取为 CUDA 构建的 xFormers
        if pytorch_mirror_type in ["cpu", "xpu", "ipex_legacy_arc", "rocm6.2", "all"] or not has_pytorch_xformers_support(pytorch_mirror_type):
            logger.debug("使用无 xFormers 安装")
            install_pytorch_with_fallback(
                torch_package=torch_without_xformers,
                custom_env=custom_env_pytorch,
                use_uv=use_uv,
                force_reinstall=force_reinstall_pytorch,
            )
            _remove_stale_xformers()
            _remove_stale_pytorch_packages(pytorch_package)
        else:
            try:
                logger.debug("尝试加上 xFormer 进行安装")
                install_pytorch(
                    torch_package=torch_with_xformers,
                    custom_env=custom_env_pytorch,
                    use_uv=use_uv,
                )
                _remove_stale_pytorch_packages(pytorch_package, xformers_package)
            except RuntimeError:
                logger.debug("尝试无 xFormers 安装")
                install_pytorch_with_fallback(
                    torch_package=torch_without_xformers,
                    custom_env=custom_env_pytorch,
                    use_uv=use_uv,
                    force_reinstall=force_reinstall_pytorch,
                )
                _remove_stale_xformers()
                _remove_stale_pytorch_packages(pytorch_package)

        logger.info("同步 InvokeAI 其他组件中")
        pip_install(
            f"invokeai=={invokeai_ver}",
            use_uv=use_uv,
            custom_env=custom_env,
        )
        logger.info("同步 InvokeAI 组件完成")

    except RuntimeError as e:
        logger.error("同步 InvokeAI 组件时发生了错误: %s", e)
        raise RuntimeError(f"同步 InvokeAI 组件时发生了错误: {e}") from e


def install_invokeai_component(
    device_type: PyTorchDeviceTypeCategory | None = None,
    invokeai_version: str | None = None,
    upgrade: bool = False,
    use_pypi_mirror: bool = False,
    use_uv: bool = True,
    force_reinstall_pytorch: bool = False,
) -> None:
    """安装 InvokeAI

    Args:
        device_type (PyTorchDeviceTypeCategory | None):
            显卡设备类型
        invokeai_version (str | None):
            指定安装 InvokeAI 的版本
        upgrade (bool):
            更新 InvokeAI
        use_pypi_mirror (bool):
            是否使用国内 PyPI 镜像
        use_uv (bool):
            是否使用 uv 安装 Python 软件包
        force_reinstall_pytorch (bool):
            是否使用 `--force-reinstall` 参数强制重装 PyTorch / xFormers

    Raises:
        RuntimeError:
            安装 InvokeAI 出现错误时
    """

    if invokeai_version is None:
        invokeai_package = "invokeai"
    else:
        invokeai_package = f"invokeai=={invokeai_version}"

    logger.info("安装 InvokeAI 核心中")
    try:
        if upgrade:
            pip_install(invokeai_package, "--no-deps", "--upgrade", use_uv=use_uv)
        else:
            pip_install(invokeai_package, "--no-deps", use_uv=use_uv)

        sync_invokeai_component(
            device_type=device_type,
            upgrade=upgrade,
            use_pypi_mirror=use_pypi_mirror,
            use_uv=use_uv,
            force_reinstall_pytorch=force_reinstall_pytorch,
        )
    except RuntimeError as e:
        logger.error("安装 InvokeAI 失败: %s", e)
        raise RuntimeError(f"安装 InvokeAI 发生错误: {e}") from e


def install_pypatchmatch(
    use_cn_mirror: bool = False,
    downloader: DownloadToolType | None = None,
) -> None:
    """为 Windows 的 PyPatchMatch 安装组件

    Args:
        use_cn_mirror (bool):
            是否使用国内下载镜像
        downloader (DownloadToolType | None):
            使用的下载器

    Raises:
        ModuleNotFoundError:
            未找到 PyPatchMatch 时
        RuntimeError:
            安装 pypatchmatch 模块组件发生错误时
    """
    if sys.platform != "win32":
        return

    try:
        package_files = importlib.metadata.files("pypatchmatch")
        if package_files is None:
            raise ModuleNotFoundError("未找到 pypatchmatch 模块文件列表")
        util = [p for p in package_files if "__init__.py" in str(p)][0]
        path = Path(util.locate()).parent
    except Exception as e:
        raise ModuleNotFoundError(f"未找到 pypatchmatch 模块路径, 无法安装 pypatchmatch 所需库: {e}") from e

    tasks = [
        (
            [
                "https://www.modelscope.cn/models/licyks/sd-webui-all-in-one/resolve/master/patchmatch/libpatchmatch_windows_amd64.dll",
                "https://huggingface.co/licyk/sd-webui-all-in-one/resolve/main/patchmatch/libpatchmatch_windows_amd64.dll",
            ],
            "libpatchmatch_windows_amd64.dll",
        ),
        (
            [
                "https://www.modelscope.cn/models/licyks/sd-webui-all-in-one/resolve/master/patchmatch/opencv_world460.dll",
                "https://huggingface.co/licyk/sd-webui-all-in-one/resolve/main/patchmatch/opencv_world460.dll",
            ],
            "opencv_world460.dll",
        ),
    ]

    logger.info("安装 PyPatchMatch 组件中")
    with TemporaryDirectory() as tmp_dir:
        tmp_dir = Path(tmp_dir)

        for urls, file in tasks:
            save_path = path / file
            if save_path.is_file():
                continue

            try:
                file_path = download_file(
                    url=urls[0] if use_cn_mirror else urls[1],
                    path=tmp_dir / file,
                    save_name=file,
                    tool=downloader,
                )
                copy_files(file_path, save_path)
            except Exception as e:
                raise RuntimeError(f"下载 '{file}' 时发生错误, 无法安装 pypatchmatch 模块组件: {e}") from e

    logger.info("PyPatchMatch 组件安装完成")


def reinstall_invokeai_pytorch(
    device_type: PyTorchDeviceTypeCategory | None = None,
    use_pypi_mirror: bool = True,
    use_uv: bool = True,
    interactive_mode: bool = False,
    list_only: bool = False,
) -> None:
    """PyTorch 重装工具

    Args:
        device_type (PyTorchDeviceTypeCategory | None):
            PyTorch 设备类型
        use_pypi_mirror (bool):
            是否使用 PyPI 国内镜像
        use_uv (bool):
            是否使用 uv 进行 PyTorch 安装
        interactive_mode (bool):
            是否启用交互模式
        list_only (bool):
            是否仅列出 PyTorch 列表并退出
    """

    def _install(
        d: PyTorchDeviceTypeCategory | None,
    ) -> None:
        install_invokeai_component(
            device_type=d,
            use_pypi_mirror=use_pypi_mirror,
            use_uv=use_uv,
            force_reinstall_pytorch=True,
        )

    def _get_torch_and_xformers_ver() -> tuple[str | None, str | None]:
        return (get_package_version_from_library("torch"), get_package_version_from_library("xformers"))

    if list_only:
        print("".join([f"- {i}. {d}" for i, d in enumerate(PYTORCH_DEVICE_CATEGORY_LIST + ["auto"], start=1)]))
        return

    has_err = False

    if interactive_mode:
        while True:
            print_divider("=")
            print("\n".join([f"- {ANSIColor.GOLD}{i}{ANSIColor.RESET}. {ANSIColor.WHITE}{d}{ANSIColor.RESET}" for i, d in enumerate(PYTORCH_DEVICE_CATEGORY_LIST + ["auto"], start=1)]))
            print_divider("=")
            if has_err:
                logger.warning("输入有误, 请重试")
            has_err = False
            torch_ver, xformers_ver = _get_torch_and_xformers_ver()
            print(
                f"当前已安装的 PyTorch 版本: {torch_ver}\n"
                f"当前已安装的 xFormers 版本: {xformers_ver}\n"
                "请输入要重装的 PyTorch 类型:\n"
                "提示:\n"
                "1. 输入类型后回车即可开始 PyTorch 重装\n"
                "2. 如果不知道使用什么类型的 PyTorch, 可输入 auto 后回车, 此时将根据设备类型自动选择最佳的 PyTorch 类型"
            )
            user_input = input("==> ").strip()
            if user_input == "exit":
                return
            if user_input == "auto" or user_input in PYTORCH_DEVICE_CATEGORY_LIST:
                if user_input == "auto":
                    logger.info("自动根据设备支持情况选择最佳 PyTorch 版本组合")
                    user_input = None
                logger.info("重装 PyTorch 中")
                _install(cast(PyTorchDeviceTypeCategory, user_input))
                logger.info("PyTorch 重装完成")
                return
            else:
                has_err = True
                continue
    else:
        logger.info("重装 PyTorch 中")
        _install(device_type)
        logger.info("PyTorch 重装完成")
