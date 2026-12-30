"""供实例安装脚本组合使用的包操作。所有读写都针对运行脚本的解释器。"""

import os
import sys
import runpy
import argparse
import tempfile
from dataclasses import dataclass, replace
from importlib import metadata
from pathlib import Path

from sd_webui_all_in_one.base_manager.base.mirrors import resolve_auto_mirror_settings
from sd_webui_all_in_one.mirror_manager import get_pypi_mirror_config
from sd_webui_all_in_one.package_analyzer import Requirement, get_missing_package_metadata_dependencies
from sd_webui_all_in_one.pkg_manager import pip_install


@dataclass(frozen=True)
class PackageMetadata:
    """已安装的发行包及其未经筛选的依赖声明。"""

    name: str
    version: str
    requires_dist: tuple[str, ...]
    provides_extra: tuple[str, ...]
    requires_python: str | None

    def requirements(self, extras: tuple[str, ...] = ()) -> list[Requirement]:
        """按当前实例和所选 extras 求值；返回可直接交给安装器的声明。

        Args:
            extras: 参与依赖解析的可选功能集合。

        Returns:
            当前环境中生效的依赖，已移除条件表达式。
        """
        result = []
        for raw in self.requires_dist:
            item = Requirement.parse(raw)
            if any(item.applies_to({"extra": extra}) for extra in ("", *extras)):
                result.append(replace(item, marker=None))
        return result


@dataclass(frozen=True)
class InstancePackages:
    """一次操作只解析一次镜像策略，保持 pip、uv 和回退目标一致。"""

    use_uv: bool
    use_pypi_mirror: bool

    def install(
        self,
        *packages: str,
        requirements: Path | None = None,
        no_deps: bool = False,
        upgrade: bool = False,
        constraints: Path | None = None,
    ) -> None:
        """安装包规格或依赖文件，保留约束和免依赖选项。

        Args:
            *packages: 传给安装器的包规格或本地 wheel 路径。
            requirements: 包含待安装包的依赖文件，与包规格二选一。
            no_deps: 是否跳过依赖安装。
            upgrade: 是否升级已安装的包。
            constraints: 限制解析版本的约束文件。

        Raises:
            ValueError: 包规格与依赖文件同时提供或均未提供。
        """
        if bool(packages) == (requirements is not None):
            raise ValueError("Provide either package specifications or a requirements file")
        args = []
        if upgrade:
            args.append("--upgrade")
        if no_deps:
            args.append("--no-deps")
        if constraints is not None:
            args.extend(["--constraint", str(constraints)])
        if requirements is not None:
            args.extend(["--requirement", str(requirements)])
        else:
            args.extend(packages)
        env = get_pypi_mirror_config(self.use_pypi_mirror)
        # A user pip.ini can otherwise reintroduce an extra index after the host disabled it.
        env["PIP_CONFIG_FILE"] = os.devnull
        env["UV_NO_CONFIG"] = "1"
        for key in ("UV_INDEX_URL", "UV_EXTRA_INDEX_URL", "PIP_TARGET", "PIP_PREFIX", "PIP_USER", "UV_TARGET", "UV_PREFIX"):
            env.pop(key, None)
        pip_install(*args, use_uv=self.use_uv, custom_env=env, auto_tool_mirror=False)

    def install_pytorch(self, mode, selection=None, *, package=None, extras=(), force=False):
        """按构建或设备类别安装，可选主包约束。

        Args:
            mode: 按构建名（build）或设备类别（device）选择。
            selection: 指定构建名或设备类别，省略时自动选择。
            package: 提供依赖约束的实例主包名，省略时不限制。
            extras: 参与依赖解析的可选功能集合。
            force: 是否强制重装选定的构建。

        Returns:
            校验后的组件名和已安装版本，缺失组件的版本为 None。

        Raises:
            ValueError: 设备类别模式下请求强制重装或找不到兼容构建。
            RuntimeError: 安装结果与选定版本不符。
        """
        from sd_webui_all_in_one import instance_pytorch

        if force and mode != "build":
            raise ValueError("Only build mode supports force")
        requirements = instance_pytorch.constraints(package, extras)
        info = instance_pytorch.resolve(mode, selection, requirements)
        print(f"PyTorch: {info['name']}", flush=True)
        actual = instance_pytorch.install(info, use_uv=self.use_uv, use_pypi_mirror=self.use_pypi_mirror, force=force)
        print(f"Verified PyTorch packages: {actual}", flush=True)
        return actual

    def complete(self, name: str, extras: tuple[str, ...] = ()) -> None:
        """补齐主包所选依赖，并锁住现有的 PyTorch 组合和主包。

        Args:
            name: 实例环境中的发行包名称。
            extras: 参与依赖解析的可选功能集合。

        Raises:
            ValueError: 主包依赖与已安装的 PyTorch 组件冲突。
            RuntimeError: 受保护版本发生变化或依赖未补齐。
        """
        from sd_webui_all_in_one import instance_pytorch

        main = self.metadata(name)
        before = {key: value for key, value in instance_pytorch.inspect().items() if value}
        pending = []
        for item in main.requirements(extras):
            if item.normalized_name in before:
                if item.url or not item.specifier.contains(before[item.normalized_name]):
                    raise ValueError(f"{item} conflicts with installed {before[item.normalized_name]}")
            else:
                pending.append(str(item))
        if pending:
            with tempfile.TemporaryDirectory() as root:
                constraints = Path(root) / "constraints.txt"
                pins = {**before, main.name: main.version}
                constraints.write_text("".join(f"{key}=={value}\n" for key, value in pins.items()), encoding="utf-8")
                self.install(*pending, constraints=constraints)
        actual = instance_pytorch.inspect()
        if any(actual[key] != value for key, value in before.items()) or self.metadata(name).version != main.version:
            raise RuntimeError(f"Protected package versions changed during completion of {name}")
        self.check(f"{name}[{','.join(extras)}]" if extras else name)

    @staticmethod
    def metadata(name: str) -> PackageMetadata:
        """仅读取发行包记录，不导入应用或设备库。

        Args:
            name: 实例环境中的发行包名称。

        Returns:
            发行包的版本、依赖、可选功能与 Python 版本要求。
        """
        dist = metadata.distribution(name)
        info = dist.metadata
        return PackageMetadata(name, dist.version, tuple(dist.requires or ()), tuple(info.get_all("Provides-Extra") or ()), next(iter(info.get_all("Requires-Python") or ()), None))

    @staticmethod
    def check(name: str) -> None:
        """复核指定主包及其所选 extras 的依赖。

        Args:
            name: 实例环境中的发行包名称。

        Raises:
            RuntimeError: 主包缺少所需依赖。
        """
        missing = get_missing_package_metadata_dependencies(name)
        if missing:
            raise RuntimeError(f"{name}: {', '.join(missing)}")


def register_instance_packages(subparsers: argparse._SubParsersAction) -> None:
    """注册实例包操作入口。

    Args:
        subparsers: 接收实例包管理命令的子解析器集合。
    """
    parser = subparsers.add_parser("instance-packages", help="实例软件包安装")
    parser.add_argument("--use-uv", action="store_true")
    parser.add_argument("--auto-mirror", action="store_true")
    parser.add_argument("--use-pypi-mirror", action="store_true")
    actions = parser.add_subparsers(dest="action", required=True)
    install = actions.add_parser("install")
    install.add_argument("--requirements", type=Path)
    install.add_argument("--constraints", type=Path)
    install.add_argument("--no-deps", action="store_true")
    install.add_argument("--upgrade", action="store_true")
    install.add_argument("packages", nargs="*")
    torch = actions.add_parser("pytorch")
    torch.add_argument("--mode", choices=["device", "build"], required=True)
    torch.add_argument("--selection")
    torch.add_argument("--package")
    torch.add_argument("--extra", action="append", default=[])
    torch.add_argument("--force", action="store_true")
    script = actions.add_parser("script")
    script.add_argument("entry", type=Path)
    script.add_argument("args", nargs=argparse.REMAINDER)
    parser.set_defaults(func=_execute)


def _execute(args: argparse.Namespace) -> None:
    policy = resolve_auto_mirror_settings(auto_mirror=args.auto_mirror, use_pypi_mirror=args.use_pypi_mirror)
    packages = InstancePackages(args.use_uv, policy["use_pypi_mirror"])
    if args.action == "pytorch":
        packages.install_pytorch(args.mode, args.selection, package=args.package, extras=tuple(args.extra), force=args.force)
        if args.package:
            packages.complete(args.package, tuple(args.extra))
        return
    if args.action == "install":
        packages.install(*args.packages, requirements=args.requirements, constraints=args.constraints, no_deps=args.no_deps, upgrade=args.upgrade)
        return
    sys.argv = [str(args.entry), *args.args]
    sys.path.insert(0, str(args.entry.resolve().parent))
    runpy.run_path(str(args.entry), init_globals={"packages": packages}, run_name="__main__")
