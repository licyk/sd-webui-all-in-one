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
        """按当前实例和所选 extras 求值；返回可直接交给安装器的声明。"""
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
        """安装包规格或依赖文件，保留约束和免依赖选项。"""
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
        """按构建或设备类别安装，可选主包约束。"""
        from sd_webui_all_in_one import instance_pytorch

        if force and mode != "build":
            raise ValueError("Only build mode supports force")
        requirements = ()
        if package:
            requirements = tuple(item for item in self.metadata(package).requirements(extras) if item.normalized_name in {"torch", "torchvision", "torchaudio", "xformers"})
            if not any(item.normalized_name == "torch" for item in requirements):
                raise ValueError(f"{package} has no active torch dependency")
        info = instance_pytorch.resolve(mode, selection, requirements)
        print(f"PyTorch: {info['name']}", flush=True)
        return instance_pytorch.install(info, use_uv=self.use_uv, use_pypi_mirror=self.use_pypi_mirror, force=force)

    def complete(self, name: str, extras: tuple[str, ...] = ()) -> None:
        """补齐主包所选依赖，并锁住现有的 PyTorch 组合和主包。"""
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
        """仅读取发行包记录，不导入应用或设备库。"""
        dist = metadata.distribution(name)
        info = dist.metadata
        return PackageMetadata(name, dist.version, tuple(dist.requires or ()), tuple(info.get_all("Provides-Extra") or ()), info.get("Requires-Python"))

    @staticmethod
    def check(name: str) -> None:
        """复核指定主包及其所选 extras 的依赖。"""
        missing = get_missing_package_metadata_dependencies(name)
        if missing:
            raise RuntimeError(f"{name}: {', '.join(missing)}")


def register_instance_packages(subparsers: argparse._SubParsersAction) -> None:
    """注册实例包操作入口。"""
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
        return
    if args.action == "install":
        packages.install(*args.packages, requirements=args.requirements, constraints=args.constraints, no_deps=args.no_deps, upgrade=args.upgrade)
        return
    sys.argv = [str(args.entry), *args.args]
    sys.path.insert(0, str(args.entry.resolve().parent))
    runpy.run_path(str(args.entry), init_globals={"packages": packages}, run_name="__main__")
