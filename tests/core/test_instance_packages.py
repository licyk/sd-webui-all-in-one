"""实例包安装使用独立解释器和真实的本地 wheel，不访问网络。"""

import os
import subprocess
import sys
import venv
from pathlib import Path
from zipfile import ZipFile

from sd_webui_all_in_one import pkg_manager
from sd_webui_all_in_one.instance_packages import InstancePackages


def test_uv_setup_failure_preserves_install_options(monkeypatch, tmp_path):
    def unavailable(**_kwargs):
        raise RuntimeError("offline")

    monkeypatch.setenv("UV_INDEX_URL", "https://example.invalid/simple")
    monkeypatch.setenv("PIP_TARGET", str(tmp_path))
    commands = []
    monkeypatch.setattr(pkg_manager, "check_and_update_pip", lambda **_: None)
    monkeypatch.setattr(pkg_manager, "check_and_update_uv", unavailable)
    monkeypatch.setattr(pkg_manager, "run_cmd", lambda cmd, **kwargs: commands.append((cmd, kwargs["custom_env"])))
    path = tmp_path / "constraints.txt"
    InstancePackages(True, False).install("demo==1", no_deps=True, upgrade=True, constraints=path)
    [(cmd, env)] = commands
    assert cmd == [Path(sys.executable).as_posix(), "-m", "pip", "install", "--upgrade", "--no-deps", "--constraint", str(path), "demo==1"]
    assert "UV_INDEX_URL" not in env and "PIP_TARGET" not in env
    assert env["PIP_CONFIG_FILE"] == os.devnull
    assert env["UV_NO_CONFIG"] == "1"
    assert env["UV_PYTHON"] == Path(sys.executable).as_posix()


def _wheel(root, name, requires="", version="1.0"):
    path = root / f"{name}-{version}-py3-none-any.whl"
    info = f"{name}-{version}.dist-info"
    with ZipFile(path, "w") as archive:
        archive.writestr(f"{info}/METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n{requires}")
        archive.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        archive.writestr(f"{info}/RECORD", "".join(f"{item},,\n" for item in [*archive.namelist(), f"{info}/RECORD"]))
    return path


def test_cli_script_installs_main_then_selected_dependencies(tmp_path):
    target = tmp_path / "target"
    venv.create(target, with_pip=True)
    python = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    core = _wheel(tmp_path, "sample_core")
    web = _wheel(tmp_path, "sample_web")
    main = _wheel(
        tmp_path,
        "sample_app",
        f'Provides-Extra: web\nRequires-Dist: sample_core @ {core.as_uri()}\nRequires-Dist: sample_web @ {web.as_uri()} ; extra == "web"\nRequires-Dist: ignored; python_version < "2"\n',
    )
    script = tmp_path / "install.py"
    script.write_text(
        """
import sys
from importlib.metadata import PackageNotFoundError
from sd_webui_all_in_one import pkg_manager
# Keep the environment's bundled pip for the offline test.
pkg_manager.check_and_update_pip = lambda **_: None
main, core, web = sys.argv[1:]
packages.install(main, no_deps=True)
meta = packages.metadata("sample-app")
assert meta.version == "1.0"
assert [r.normalized_name for r in meta.requirements()] == ["sample-core"]
assert [r.normalized_name for r in meta.requirements(("web",))] == ["sample-core", "sample-web"]
try:
    packages.metadata("sample-core")
except PackageNotFoundError:
    pass
else:
    raise AssertionError("no-deps was ignored")
packages.complete("sample-app", ("web",))
packages.check("sample-app[web]")
""",
        encoding="utf-8",
    )
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2]), PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    subprocess.run([python, "-m", "sd_webui_all_in_one", "instance-packages", "script", script, main, core, web], cwd=tmp_path, env=env, check=True)


def test_completion_cannot_replace_torch_through_a_transitive_dependency(tmp_path):
    target = tmp_path / "target"
    venv.create(target, with_pip=True)
    python = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    installed = _wheel(tmp_path, "torch")
    replacement = _wheel(tmp_path, "torch", version="2.0")
    plugin = _wheel(tmp_path, "plugin", f"Requires-Dist: torch @ {replacement.as_uri()}\n")
    main = _wheel(tmp_path, "sample_app", f"Requires-Dist: plugin @ {plugin.as_uri()}\n")
    script = tmp_path / "conflict.py"
    script.write_text(
        """
import sys
from sd_webui_all_in_one import pkg_manager
pkg_manager.check_and_update_pip = lambda **_: None
packages.install(*sys.argv[1:], no_deps=True)
packages.complete("sample-app")
""",
        encoding="utf-8",
    )
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2]), PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    result = subprocess.run(
        [python, "-m", "sd_webui_all_in_one", "instance-packages", "script", script, installed, main],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    assert result.returncode != 0
    assert b"ResolutionImpossible" in result.stdout, result.stdout
    subprocess.run([python, "-c", "from importlib.metadata import version; assert version('torch') == '1.0'"], check=True)
