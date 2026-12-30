"""PyTorch 状态、安装和回退策略。"""

import sys
from pathlib import Path
from typing import cast

from sd_webui_all_in_one.mirror_manager import (
    get_auto_pypi_mirror_config,
)
from sd_webui_all_in_one.pytorch_manager import (
    query_pytorch_info_from_library,
    auto_detect_available_pytorch_type,
    auto_detect_pytorch_device_category,
    get_pytorch_mirror,
    get_pytorch_mirror_type,
    display_pytorch_config,
    export_pytorch_list,
    find_latest_pytorch_info,
    find_pytorch_update_target,
    find_torch_requirement,
    get_gpu_list,
    normalize_pytorch_version_suffix,
    resolve_pytorch_selection,
    PyTorchVersionInfo,
    PyTorchDeviceType,
    PyTorchDeviceTypeCategory,
)
from sd_webui_all_in_one.pytorch_manager.rocm_policy import (
    find_latest_multi_arch_entry_for_rocm_line,
    get_rocm_version_line,
    is_official_rocm_dtype,
    is_rocm_preferred_source_switch,
)
from sd_webui_all_in_one.env_manager import generate_uv_and_pip_env_mirror_config
from sd_webui_all_in_one.package_analyzer import (
    Requirement,
    Version,
    get_package_version_from_library,
)
from sd_webui_all_in_one.config import (
    LOGGER_LEVEL,
    LOGGER_COLOR,
    LOGGER_NAME,
)
from sd_webui_all_in_one.logger import get_logger
from sd_webui_all_in_one.pkg_manager import install_pytorch
from sd_webui_all_in_one.cmd import run_cmd
from sd_webui_all_in_one.utils import (
    print_divider,
)

logger = get_logger(
    name=LOGGER_NAME,
    level=LOGGER_LEVEL,
    color=LOGGER_COLOR,
)


from sd_webui_all_in_one.base_manager.base.models import PyTorchUpdateStatus


def get_pytorch_update_status() -> PyTorchUpdateStatus:
    """获取当前环境中 PyTorch 的详细更新状态。

    从已安装的 ``torch`` 版本后缀推断并规范化 PyTorch 类型。无法识别
    类型时使用 ``all``。然后在该类型和自动检测到的推荐类型 (属于同一构建
    系列时, 如 ``cu130`` 与 ``cu132``) 中查找最新的受支持版本进行比较,
    使已安装类型停止更新时仍能发现推荐类型中更新的版本。

    Returns:
        PyTorchUpdateStatus:
            PyTorch 安装状态、设备类型、当前版本、最新版本及错误信息。
    """
    current_version = get_package_version_from_library("torch")

    _, separator, suffix = (current_version or "").partition("+")
    dtype = normalize_pytorch_version_suffix(suffix) if separator else None
    resolved_dtype: PyTorchDeviceType = dtype or "all"
    # GPU 列表只获取一次, 设备支持情况与推荐类型共用同一份检测结果
    gpu_list = get_gpu_list()
    recommended_dtype = auto_detect_available_pytorch_type(gpu_list)
    try:
        latest_info = find_pytorch_update_target(
            resolved_dtype,
            recommended_dtype,
            pytorch_list=export_pytorch_list(gpu_list),
        )
    except ValueError as exc:
        return PyTorchUpdateStatus(
            installed=current_version is not None,
            current_version=current_version,
            device_type=resolved_dtype,
            latest_version=None,
            latest_name=None,
            has_update=current_version is None,
            error=str(exc),
            recommended_device_type=recommended_dtype,
        )
    latest_dtype = latest_info["dtype"]
    device_type_changed = latest_dtype != resolved_dtype
    latest_torch = find_torch_requirement(latest_info.get("torch_ver") or "")
    if latest_torch is None or not latest_torch.specifier:
        return PyTorchUpdateStatus(
            installed=current_version is not None,
            current_version=current_version,
            device_type=resolved_dtype,
            latest_version=None,
            latest_name=latest_info.get("name"),
            has_update=current_version is None,
            error=f"PyTorch 版本表中的 '{latest_dtype}' 类型缺少可比较的 torch 版本",
            latest_device_type=latest_dtype,
            recommended_device_type=recommended_dtype,
            device_type_changed=device_type_changed,
        )

    latest_version = latest_torch.specifier.specifiers[0].version
    if current_version is None:
        has_update = True
    elif device_type_changed:
        # 不同设备类型的本地版本号 (如 +cu130 / +cu132) 不可比较, 只比较公共版本号
        current_public = Version.parse(current_version).without_local()
        latest_public = Version.parse(latest_version).without_local()
        has_update = current_public < latest_public
        if not has_update and current_public == latest_public and is_rocm_preferred_source_switch(resolved_dtype, latest_dtype):
            has_update = True
    else:
        has_update = Version.parse(current_version) < Version.parse(latest_version)

    if has_update and device_type_changed and current_version is not None:
        logger.info(
            "当前设备推荐的 '%s' 类型存在比已安装的 '%s' 类型更新的 PyTorch 版本: %s -> %s",
            latest_dtype,
            resolved_dtype,
            current_version,
            latest_version,
        )
    return PyTorchUpdateStatus(
        installed=current_version is not None,
        current_version=current_version,
        device_type=resolved_dtype,
        latest_version=latest_version,
        latest_name=latest_info.get("name"),
        has_update=has_update,
        latest_device_type=latest_dtype,
        recommended_device_type=recommended_dtype,
        device_type_changed=device_type_changed,
    )


def check_pytorch_version() -> bool:
    """检查当前环境中的 PyTorch 是否需要更新。

    Returns:
        bool:
            未安装 PyTorch 或当前版本低于版本表中的最新版本时返回 True，
            否则返回 False。

    Raises:
        ValueError:
            无法从版本表获取可比较的 PyTorch 版本时抛出。
    """
    status = get_pytorch_update_status()
    if status.error is not None:
        raise ValueError(status.error)
    return status.has_update


def _has_prerelease_extras_requirement(
    packages: str | None,
) -> bool:
    """检查软件包声明中是否存在带有 extras 且固定为预发布版本的软件包

    带有 extras 的软件包 (如 `torchvision[device-all]==0.23.0a0+rocm7.13.0`) 会通过 extras 依赖同为预发布版本的软件包,
    而 uv 默认只允许直接声明的软件包使用预发布版本, 此时需要允许 uv 使用预发布版本才能完成依赖解析。

    Args:
        packages (str | None):
            以空格分隔的软件包声明

    Returns:
        bool:
            存在带有 extras 且固定为预发布版本的软件包时返回 True
    """
    for package in (packages or "").split():
        requirement = Requirement.try_parse(package)
        if requirement is None or not requirement.extras:
            continue
        for spec in requirement.specifier:
            pinned_version = spec.parsed_version
            if spec.operator in ("==", "===") and pinned_version is not None and pinned_version.is_prerelease:
                return True
    return False


def prepare_pytorch_install_info(
    pytorch_mirror_type: PyTorchDeviceType | None = None,
    custom_pytorch_package: str | None = None,
    custom_xformers_package: str | None = None,
    use_cn_mirror: bool = False,
) -> tuple[str | None, str | None, dict[str, str]]:
    """配置安装 PyTorch 所需的 PyTorch, xFormers 包版本声明和 PyTorch 镜像源

    Args:
        pytorch_mirror_type (PyTorchDeviceType | None):
            指定的 PyTorch 镜像源类型
        custom_pytorch_package (str | None):
            自定义 PyTorch 软件包版本声明, 例如: `torch==2.3.0+cu118 torchvision==0.18.0+cu118 torchaudio==2.3.0+cu118`
        custom_xformers_package (str | None):
            自定义 xFormers 软件包版本声明, 例如: `xformers===0.0.26.post1+cu118`
        use_cn_mirror (bool):
            是否使用国内镜像

    Returns:
        tuple[str | None, str | None, dict[str, str]]:
            PyTorch 软件包版本声明, xFormers 软件包版本声明, 带有 PyPI 镜像源配置的环境变量字典

    Raises:
        ValueError:
            PyTorch 类型不存在、当前平台不支持该类型, 或 Windows 平台使用了不可用的 PyTorch 官方 ROCm wheel 后缀时
    """

    def _update_mirror(
        dtype: PyTorchDeviceType,
    ) -> None:
        url, kind = get_pytorch_mirror(
            dtype=dtype,
            use_cn_mirror=use_cn_mirror,
        )
        mirrors[kind] = url

    def _update_official_rocm_extra_index(
        dtype: PyTorchDeviceType,
    ) -> None:
        if not is_official_rocm_dtype(dtype):
            return
        try:
            info = find_latest_pytorch_info(dtype)
        except ValueError:
            return
        extra_index_url = info["extra_index_mirror"]["mirror" if use_cn_mirror else "official"]
        if extra_index_url:
            mirrors["extra_index_url"] = extra_index_url

    torch_requirement: Requirement | None = None
    mirrors: dict[str, str | list[str] | None] = {
        "index_url": [],
        "extra_index_url": [],
        "find_links": [],
    }

    # 配置 PyTorch 软件包列表
    if custom_pytorch_package is None:
        if pytorch_mirror_type is not None:
            pytorch_info = resolve_pytorch_selection(pytorch_mirror_type)
        else:
            pytorch_info = find_latest_pytorch_info(auto_detect_available_pytorch_type())
        device_type = pytorch_info["dtype"]
        mirrors["index_url"] = pytorch_info["index_mirror"]["mirror"] if use_cn_mirror else pytorch_info["index_mirror"]["official"]
        mirrors["extra_index_url"] = pytorch_info["extra_index_mirror"]["mirror"] if use_cn_mirror else pytorch_info["extra_index_mirror"]["official"]
        mirrors["find_links"] = pytorch_info["find_links"]["mirror"] if use_cn_mirror else pytorch_info["find_links"]["official"]
        torch_ver = pytorch_info["torch_ver"]
        xformers_ver = pytorch_info["xformers_ver"]
    else:
        device_type = None
        torch_requirement = find_torch_requirement(custom_pytorch_package)
        torch_ver = custom_pytorch_package
        xformers_ver = custom_xformers_package

    # 配置 PyTorch 镜像源
    if custom_pytorch_package is None:
        _update_mirror(cast(PyTorchDeviceType, device_type))
    elif pytorch_mirror_type is not None:
        _update_mirror(pytorch_mirror_type)
        _update_official_rocm_extra_index(pytorch_mirror_type)
    elif torch_requirement is not None and torch_requirement.specifier:
        # 声明了 PyTorch 版本
        torch_version, separator, torch_suffix = torch_requirement.specifier.specifiers[0].version.partition("+")
        if separator and sys.platform == "win32" and is_official_rocm_dtype(torch_suffix.strip().casefold()):
            rocm_line = get_rocm_version_line(torch_suffix)
            multi_arch_entry = find_latest_multi_arch_entry_for_rocm_line(rocm_line, sys.platform) if rocm_line is not None else None
            if multi_arch_entry is not None:
                raise ValueError(f"Windows 平台不支持 PyTorch 官方 ROCm wheel 后缀 '+{torch_suffix}', 请改用 AMD 多架构 wheel, 例如: {multi_arch_entry.get('torch_ver')}")
        suffix_dtype = normalize_pytorch_version_suffix(torch_suffix) if separator else None
        if suffix_dtype is not None:
            # 存在可识别的类型声明
            _update_mirror(suffix_dtype)
            _update_official_rocm_extra_index(suffix_dtype)
        else:
            # 不存在类型声明或类型声明无法识别时
            mirror_device_type: PyTorchDeviceTypeCategory = auto_detect_pytorch_device_category() if device_type is None else cast(PyTorchDeviceTypeCategory, device_type)
            _update_mirror(
                get_pytorch_mirror_type(
                    torch_ver=torch_version,
                    device_type=mirror_device_type,
                )
            )
    else:
        _update_mirror(auto_detect_available_pytorch_type())

    custom_env = generate_uv_and_pip_env_mirror_config(
        index_url=mirrors["index_url"],
        extra_index_url=mirrors["extra_index_url"],
        find_links=mirrors["find_links"],
    )
    if _has_prerelease_extras_requirement(torch_ver):
        custom_env["UV_PRERELEASE"] = "allow"

    return (torch_ver, xformers_ver, custom_env)


def install_pytorch_for_webui(
    pytorch_package: str | None = None,
    xformers_package: str | None = None,
    custom_env: dict[str, str] | None = None,
    use_uv: bool = True,
) -> None:
    """为 WebUI 环境安装 PyTorch

    Args:
        pytorch_package: (str | None):
            PyTorch 包版本声明
        xformers_package (str | None):
            xFormers 包版本声明
        custom_env (dict[str, str] | None):
            环境变量字典, 用于设置安装 PyTorch 时使用的 PyTorch 镜像源
        use_uv (bool):
            是否使用 uv 进行 PyTorch 安装
    """
    logger.info("检查 PyTorch / xFormers 是否需要安装")
    need_install_pytorch = False
    need_install_xformers = False
    if pytorch_package is not None and get_package_version_from_library("torch") is None:
        need_install_pytorch = True

    if xformers_package is not None and get_package_version_from_library("xformers") is None:
        need_install_xformers = True

    if not need_install_pytorch and not need_install_xformers:
        logger.info("PyTorch / xFormers 已安装")
        return

    install_pytorch_with_fallback(
        torch_package=pytorch_package,
        xformers_package=xformers_package,
        custom_env=custom_env,
        use_uv=use_uv,
    )

    logger.info("PyTorch / xFormers 安装完成")


def uninstall_stale_pytorch_packages(
    *packages: str | list[str] | None,
) -> None:
    """卸载已安装但未包含在软件包声明中的 PyTorch 组件 (torchvision / torchaudio / xFormers)

    使用 `--force-reinstall` 强制重装 PyTorch 时只会重装声明中的软件包, 未包含在声明中的旧版组件会残留在环境中,
    并且与重装后的 PyTorch 不兼容, 因此需要卸载。

    Args:
        *packages (str | list[str] | None):
            本次安装的软件包声明, 例如: `torch==2.8.0+cu128 torchvision==0.23.0+cu128`
    """
    requested_names: set[str] = set()
    for package in packages:
        if package is None:
            continue
        for item in package.split() if isinstance(package, str) else package:
            requirement = Requirement.try_parse(item)
            if requirement is not None:
                requested_names.add(requirement.normalized_name)

    stale_names: list[str] = []
    for name in ("torchvision", "torchaudio", "xformers"):
        if name in requested_names:
            continue
        if get_package_version_from_library(name) is None:
            continue
        stale_names.append(name)

    if len(stale_names) == 0:
        return

    logger.warning("卸载未包含在本次安装中的旧版 PyTorch 组件以避免不兼容: %s", ", ".join(stale_names))
    run_cmd([Path(sys.executable).as_posix(), "-m", "pip", "uninstall", *stale_names, "-y"])


def install_pytorch_build(info: PyTorchVersionInfo, use_pypi_mirror: bool, use_uv: bool, enable_force_reinstall: bool = False) -> None:
    """按版本表中的确切组合安装，不触发特定应用的更新或快照。

    Args:
        info: 版本目录中选定的构建及其安装源。
        use_pypi_mirror: 是否使用镜像源。
        use_uv: 是否优先使用 uv 安装。
        enable_force_reinstall: 是否强制重新安装已有组件。
    """
    custom_env = generate_uv_and_pip_env_mirror_config(
        index_url=info["index_mirror"]["mirror"] if use_pypi_mirror else info["index_mirror"]["official"],
        extra_index_url=info["extra_index_mirror"]["mirror"] if use_pypi_mirror else info["extra_index_mirror"]["official"],
        find_links=info["find_links"]["mirror"] if use_pypi_mirror else info["find_links"]["official"],
    )
    if _has_prerelease_extras_requirement(info["torch_ver"]):
        custom_env["UV_PRERELEASE"] = "allow"
    logger.info("安装 PyTorch 中")
    install_pytorch_with_fallback(
        torch_package=info["torch_ver"],
        xformers_package=info["xformers_ver"],
        custom_env=custom_env,
        use_uv=use_uv,
        force_reinstall=enable_force_reinstall,
    )
    if enable_force_reinstall:
        uninstall_stale_pytorch_packages(info["torch_ver"], info["xformers_ver"])


def reinstall_pytorch(
    pytorch_name: str | None = None,
    pytorch_index: int | None = None,
    use_pypi_mirror: bool = True,
    use_uv: bool = True,
    interactive_mode: bool = False,
    list_only: bool = False,
    force_reinstall: bool = False,
) -> None:
    """PyTorch 重装工具

    Args:
        pytorch_name (str | None):
            PyTorch 版本组合名称
        pytorch_index (int | None):
            PyTorch 版本组合索引值
        use_pypi_mirror (bool):
            是否使用 PyPI 国内镜像
        use_uv (bool):
            是否使用 uv 进行 PyTorch 安装
        interactive_mode (bool):
            是否启用交互模式
        list_only (bool):
            是否仅列出 PyTorch 列表并退出
        force_reinstall (bool):
            是否强制重装 PyTorch
    """

    def _install(
        input_name: str | None = None,
        input_index: int | None = None,
    ) -> None:
        info = query_pytorch_info_from_library(
            pytorch_name=input_name,
            pytorch_index=input_index,
        )
        install_pytorch_build(info, use_pypi_mirror, use_uv, enable_force_reinstall)

    def _get_torch_and_xformers_ver() -> tuple[str | None, str | None]:
        return (get_package_version_from_library("torch"), get_package_version_from_library("xformers"))

    pytorch_list = export_pytorch_list()

    if list_only:
        print_divider("=")
        display_pytorch_config(pytorch_list)
        print_divider("=")
        return

    display_model = True
    input_err = (0, None)
    enable_force_reinstall = force_reinstall
    if interactive_mode:
        while True:
            if display_model:
                print_divider("=")
                display_pytorch_config(pytorch_list)
                print_divider("=")

            display_model = True
            enable_force_reinstall = False
            i, m = input_err
            if i == 1:
                logger.warning("输入有误, 请重试")
            elif i == 2:
                logger.warning("输入的数字有误, %s, 请重新输入", m)
            input_err = (0, None)
            torch_ver, xformers_ver = _get_torch_and_xformers_ver()
            print(
                f"当前已安装的 PyTorch 版本: {torch_ver}\n"
                f"当前已安装的 xFormers 版本: {xformers_ver}\n"
                "请选择 PyTorch 版本\n"
                "提示:\n"
                "1. PyTorch 版本通常来说选择最新版的即可\n"
                "2. 驱动支持的最高 CUDA 版本需要大于或等于要安装的 PyTorch 中所带的 CUDA 版本, 若驱动支持的最高 CUDA 版本低于要安装的 PyTorch 中所带的 CUDA 版本, 可尝试更新显卡驱动, 或者选择 CUDA 版本更低的 PyTorch\n"
                "3. 输入数字后回车即可选择安装指定的 PyTorch 版本组合\n"
                "4. 输入 auto 后回车可以自动根据设备支持情况选择最佳 PyTorch 版本组合进行安装\n"
                "5. 输入 exit 后回车退出 PyTorch 重装"
            )
            user_input = input("==> ").strip()

            if user_input == "exit":
                return

            if user_input == "auto":
                if input("是否启用强制重装? [y/N] ").strip().lower() in ["yes", "y"]:
                    enable_force_reinstall = True

                logger.info("自动根据设备支持情况选择最佳 PyTorch 版本组合中")
                pytorch, xformers, custom_env = prepare_pytorch_install_info(use_cn_mirror=use_pypi_mirror)
                logger.info("安装 PyTorch 中")
                install_pytorch_with_fallback(
                    torch_package=pytorch,
                    xformers_package=xformers,
                    custom_env=custom_env,
                    use_uv=use_uv,
                    force_reinstall=enable_force_reinstall,
                )
                if enable_force_reinstall:
                    uninstall_stale_pytorch_packages(pytorch, xformers)
                return

            try:
                index = int(user_input)
            except ValueError:
                input_err = (1, None)
                continue

            try:
                if input("是否启用强制重装? [y/N] ").strip().lower() in ["yes", "y"]:
                    enable_force_reinstall = True

                _install(input_index=index)
                return
            except ValueError as e:
                input_err = (1, str(e))
                continue

    else:
        _install(
            input_name=pytorch_name,
            input_index=pytorch_index,
        )


def install_pytorch_with_fallback(
    torch_package: str | list[str] | None = None,
    xformers_package: str | list[str] | None = None,
    custom_env: dict[str, str] | None = None,
    use_uv: bool = True,
    force_reinstall: bool = False,
) -> None:
    """使用 Pip / uv 安装 PyTorch 和 Xformers, 当失败时尝试使用回退方式安装 PyTorch

    Args:
        torch_package (str | list[str] | None):
            PyTorch 软件包名称
        xformers_package (str | list[str] | None):
            Xformers 软件包名称
        custom_env (dict[str, str] | None):
            自定义环境变量
        use_uv (bool):
            是否使用 uv
        force_reinstall (bool):
            是否使用 `--force-reinstall` 参数强制重装 PyTorch / xFormers, 此时 xFormers 会附加 `--no-deps` 参数以避免重复重装 PyTorch

    Raises:
        RuntimeError:
            安装 PyTorch / xFormers 或使用回退方式安装时发生错误
    """

    def _package_to_list(
        package: str | list[str] | None,
    ) -> list[str] | None:
        if package is None:
            return None
        if isinstance(package, str):
            return package.split()
        return package.copy()

    def _append_arg(
        package: list[str] | None,
        arg: str,
    ) -> list[str] | None:
        if package is None:
            return None
        package_with_arg = package.copy()
        if arg not in package_with_arg:
            package_with_arg.append(arg)
        return package_with_arg

    def _append_no_deps(
        package: list[str] | None,
    ) -> list[str] | None:
        return _append_arg(package, "--no-deps")

    def _append_force_reinstall(
        package: list[str] | None,
    ) -> list[str] | None:
        if not force_reinstall:
            return package
        return _append_arg(package, "--force-reinstall")

    def _append_xformers_force_reinstall(
        package: list[str] | None,
    ) -> list[str] | None:
        if not force_reinstall:
            return package
        # 强制重装 xFormers 时会连同其依赖的 PyTorch 再次重装, 使用 --no-deps 避免重复重装 PyTorch
        return _append_force_reinstall(_append_no_deps(package))

    def _dedupe_mirror_values(
        values: list[str],
    ) -> list[str]:
        deduped_values: list[str] = []
        for value in values:
            if value not in deduped_values:
                deduped_values.append(value)
        return deduped_values

    def _get_mirror_values(
        env: dict[str, str] | None,
        env_names: tuple[str, ...],
        split_comma: bool = False,
    ) -> list[str]:
        if env is None:
            return []

        mirror_values: list[str] = []
        for env_name in env_names:
            mirror_value = env.get(env_name)
            if mirror_value is None:
                continue

            if split_comma:
                mirror_value = mirror_value.replace(",", " ")

            mirror_values.extend([x.strip() for x in mirror_value.split() if x.strip() != ""])

        return _dedupe_mirror_values(mirror_values)

    def _get_first_mirror_value(
        env: dict[str, str] | None,
        env_names: tuple[str, ...],
    ) -> str | None:
        mirror_values = _get_mirror_values(env=env, env_names=env_names)
        if len(mirror_values) == 0:
            return None
        return mirror_values[0]

    def _build_merged_pypi_mirror_env(
        auto_pypi_mirror_env: dict[str, str] | None,
    ) -> dict[str, str]:
        if auto_pypi_mirror_env is None:
            auto_pypi_mirror_env = get_auto_pypi_mirror_config(custom_env=custom_env)

        custom_extra_index_url = _get_mirror_values(custom_env, ("PIP_EXTRA_INDEX_URL", "UV_INDEX"))
        auto_extra_index_url = _get_mirror_values(auto_pypi_mirror_env, ("PIP_EXTRA_INDEX_URL", "UV_INDEX"))
        extra_index_url = _dedupe_mirror_values(custom_extra_index_url + auto_extra_index_url)

        custom_find_links = _get_mirror_values(custom_env, ("PIP_FIND_LINKS", "UV_FIND_LINKS"), split_comma=True)
        auto_find_links = _get_mirror_values(auto_pypi_mirror_env, ("PIP_FIND_LINKS", "UV_FIND_LINKS"), split_comma=True)
        find_links = _dedupe_mirror_values(custom_find_links + auto_find_links)

        index_url = _get_first_mirror_value(custom_env, ("PIP_INDEX_URL", "UV_DEFAULT_INDEX"))
        if index_url is None:
            index_url = _get_first_mirror_value(auto_pypi_mirror_env, ("PIP_INDEX_URL", "UV_DEFAULT_INDEX"))
        if index_url is None and len(custom_extra_index_url) > 0:
            index_url = custom_extra_index_url[0]
        if index_url is None:
            index_url = ""

        return generate_uv_and_pip_env_mirror_config(
            index_url=index_url,
            extra_index_url=extra_index_url,
            find_links=find_links,
            origin_env=custom_env,
        )

    try:
        install_pytorch(
            torch_package=_append_force_reinstall(_package_to_list(torch_package)) if force_reinstall else torch_package,
            xformers_package=_append_xformers_force_reinstall(_package_to_list(xformers_package)) if force_reinstall else xformers_package,
            custom_env=custom_env,
            use_uv=use_uv,
        )
    except RuntimeError:
        logger.warning("安装 PyTorch 时发生错误, 尝试使用回退方式安装 PyTorch")
        origin_torch_package = _package_to_list(torch_package)
        origin_xformers_package = _package_to_list(xformers_package)
        fallback_torch_package = _append_force_reinstall(_append_no_deps(origin_torch_package))
        fallback_xformers_package = _append_force_reinstall(_append_no_deps(origin_xformers_package))
        auto_pypi_mirror_env: dict[str, str] | None = None
        reinstalled = False
        try:
            install_pytorch(
                torch_package=fallback_torch_package,
                xformers_package=fallback_xformers_package,
                custom_env=custom_env,
                use_uv=use_uv,
            )
            reinstalled = True
            # 此处仅补全依赖, 强制重装会从 PyPI 镜像源重新获取 PyTorch, 因此不使用 --force-reinstall
            auto_pypi_mirror_env = get_auto_pypi_mirror_config(custom_env=custom_env)
            install_pytorch(
                torch_package=origin_torch_package,
                xformers_package=origin_xformers_package,
                custom_env=auto_pypi_mirror_env,
                use_uv=use_uv,
            )
        except RuntimeError as fallback_error:
            logger.warning("使用回退方式安装 PyTorch 时发生错误, 尝试合并镜像源后安装 PyTorch")
            try:
                install_pytorch(
                    torch_package=origin_torch_package if reinstalled else _append_force_reinstall(origin_torch_package),
                    xformers_package=origin_xformers_package if reinstalled else _append_xformers_force_reinstall(origin_xformers_package),
                    custom_env=_build_merged_pypi_mirror_env(auto_pypi_mirror_env=auto_pypi_mirror_env),
                    use_uv=use_uv,
                )
            except RuntimeError as merged_mirror_error:
                raise RuntimeError(f"使用回退方式安装 PyTorch 时发生错误: {fallback_error}; 使用合并镜像源安装 PyTorch 时发生错误: {merged_mirror_error}") from merged_mirror_error
