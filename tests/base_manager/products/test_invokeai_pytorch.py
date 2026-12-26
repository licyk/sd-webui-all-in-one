from pathlib import Path

import pytest

from sd_webui_all_in_one.base_manager.invokeai_base import components, lifecycle

INVOKEAI_6_14_REQUIRES = [
    'torch<3.0,>=2.7.0; sys_platform != "darwin"',
    'torch<2.8.0,>=2.7.0; sys_platform == "darwin"',
    "torchsde",
    "torchvision",
    'xformers>=0.0.28.post1; sys_platform != "darwin" and extra == "xformers"',
    'torch==2.7.1+cu128; (sys_platform != "linux" or platform_machine != "aarch64") and extra == "cuda"',
]

# InvokeAI 7.0 的真实声明形态: 同一软件包按平台/extra 拆成多条分支,
# 且 Windows ARM64 分支排在第一条。
INVOKEAI_7_0_REQUIRES = [
    'torch<3.0,>=2.7.0; sys_platform != "darwin"',
    'torch<2.8.0,>=2.7.0; sys_platform == "darwin"',
    'torch==2.14.0+cu134; sys_platform == "win32" and platform_machine == "ARM64"',
    'torchvision==0.29.0+cu134; sys_platform == "win32" and platform_machine == "ARM64"',
    "torchvision",
    'torchvision==0.28.0+cu130; ((sys_platform == "linux" and platform_machine == "x86_64") or (sys_platform == "win32" and platform_machine != "ARM64")) and extra == "cuda"',
    'xformers>=0.0.28.post1; sys_platform != "darwin" and extra == "xformers"',
]


def _use_requires(monkeypatch, requires):
    monkeypatch.setattr(components.importlib.metadata, "requires", lambda name: requires if name == "invokeai" else [])


def _use_environment(monkeypatch, **fields):
    monkeypatch.setattr(components, "default_environment", lambda: {"python_version": "3.12", **fields})


def test_invokeai_pytorch_requires_skip_windows_arm64_pins(monkeypatch):
    """Windows ARM64 专用的 torch/torchvision 版本固定不得泄漏到其它平台."""
    _use_requires(monkeypatch, INVOKEAI_7_0_REQUIRES)
    _use_environment(monkeypatch, sys_platform="linux", platform_machine="x86_64")

    assert components.get_pytorch_for_invokeai() == "torch<3.0,>=2.7.0 torchvision"


def test_invokeai_pytorch_requires_keep_macos_range(monkeypatch):
    """macOS 使用独立的上界, 不能被其它平台的声明覆盖."""
    _use_requires(monkeypatch, INVOKEAI_7_0_REQUIRES)
    _use_environment(monkeypatch, sys_platform="darwin", platform_machine="arm64")

    assert components.get_pytorch_for_invokeai() == "torch<2.8.0,>=2.7.0 torchvision"


def test_invokeai_pytorch_requires_keep_windows_arm64_pins(monkeypatch):
    """Windows ARM64 上这些固定才是正确的, 必须保留."""
    _use_requires(monkeypatch, INVOKEAI_7_0_REQUIRES)
    _use_environment(monkeypatch, sys_platform="win32", platform_machine="ARM64")

    assert components.get_pytorch_for_invokeai() == "torch<3.0,>=2.7.0 torch==2.14.0+cu134 torchvision==0.29.0+cu134 torchvision"


def test_invokeai_xformers_requires_respect_extra_marker(monkeypatch):
    """xformers 声明带 extra 标记, 未请求 extra 时不应下发."""
    _use_requires(monkeypatch, INVOKEAI_7_0_REQUIRES)
    _use_environment(monkeypatch, sys_platform="linux", platform_machine="x86_64")

    assert components.get_xformers_for_invokeai() == ""


def test_invokeai_pytorch_requires_without_invokeai(monkeypatch):
    """未安装 InvokeAI 时返回空字符串, 由调用方回退到 PyTorch 版本表."""

    def missing(_name):
        raise components.importlib.metadata.PackageNotFoundError

    monkeypatch.setattr(components.importlib.metadata, "requires", missing)

    assert components.get_pytorch_for_invokeai() == ""
    assert components.get_xformers_for_invokeai() == ""


def test_invokeai_torch_version_specs_only_keep_applicable_markers(monkeypatch):
    monkeypatch.setattr(lifecycle.importlib.metadata, "requires", lambda name: INVOKEAI_6_14_REQUIRES if name == "invokeai" else [])
    monkeypatch.setattr(lifecycle, "default_environment", lambda: {"sys_platform": "linux", "platform_machine": "x86_64"})

    assert lifecycle.get_invokeai_torch_version_specs() == [("<", "3.0"), (">=", "2.7.0")]
    assert lifecycle.get_invokeai_require_torch_version() == "2.7.0"

    monkeypatch.setattr(lifecycle, "default_environment", lambda: {"sys_platform": "darwin", "platform_machine": "arm64"})
    assert lifecycle.get_invokeai_torch_version_specs() == [("<", "2.8.0"), (">=", "2.7.0")]


def test_invokeai_torch_version_specs_return_none_when_missing(monkeypatch):
    def missing(_name):
        raise lifecycle.importlib.metadata.PackageNotFoundError

    monkeypatch.setattr(lifecycle.importlib.metadata, "requires", missing)

    assert lifecycle.get_invokeai_torch_version_specs() is None
    assert lifecycle.get_invokeai_require_torch_version() == "2.2.2"


def test_invokeai_mirror_type_uses_pytorch_version_table(monkeypatch):
    calls = []
    monkeypatch.setattr(lifecycle, "get_invokeai_torch_version_specs", lambda: [("<", "3.0"), (">=", "2.7.0")])
    monkeypatch.setattr(components, "auto_detect_available_pytorch_type", lambda: "cu130")
    monkeypatch.setattr(
        components,
        "find_pytorch_info_for_torch_requirement",
        lambda **kwargs: calls.append(kwargs) or {"name": "Torch 2.14.0 (CUDA 13.0) + xFormers 0.0.35", "dtype": "cu130"},
    )
    monkeypatch.setattr(components, "get_pytorch_mirror_type", lambda **_kwargs: (_ for _ in ()).throw(AssertionError("should not fall back")))

    assert components.get_pytorch_mirror_type_for_ivnokeai("cuda") == "cu130"
    assert calls == [{"device_category": "cuda", "torch_specs": [("<", "3.0"), (">=", "2.7.0")], "preferred_dtype": "cu130"}]


def test_invokeai_install_target_returns_selected_version_info(monkeypatch):
    selected = {
        "name": "Torch 2.15.0 (ROCm 10.2.0)",
        "dtype": "rocm10",
        "torch_ver": "torch[device-all]==2.15.0+rocm10.2.0 torchvision[device-all]==0.29.2+rocm10.2.0 torchaudio==2.11.1+rocm10.2.0",
    }
    monkeypatch.setattr(lifecycle, "get_invokeai_torch_version_specs", lambda: [("<", "3.0"), (">=", "2.7.0")])
    monkeypatch.setattr(components, "auto_detect_available_pytorch_type", lambda: "rocm10")
    monkeypatch.setattr(components, "find_pytorch_info_for_torch_requirement", lambda **_kwargs: selected)

    dtype, info = components.resolve_pytorch_install_target_for_ivnokeai("rocm")

    assert dtype == "rocm10"
    assert info is selected


def test_invokeai_mirror_type_falls_back_when_table_has_no_match(monkeypatch):
    monkeypatch.setattr(lifecycle, "get_invokeai_torch_version_specs", lambda: [(">=", "9.0")])
    monkeypatch.setattr(lifecycle, "get_invokeai_require_torch_version", lambda: "9.0")
    monkeypatch.setattr(components, "auto_detect_available_pytorch_type", lambda: "cu130")
    monkeypatch.setattr(components, "find_pytorch_info_for_torch_requirement", lambda **_kwargs: None)
    monkeypatch.setattr(components, "get_pytorch_mirror_type", lambda torch_ver, device_type: f"{device_type}-{torch_ver}")

    assert components.get_pytorch_mirror_type_for_ivnokeai("cuda") == "cuda-9.0"


def test_invokeai_rocm_fallback_prefers_auto_detected_multi_arch(monkeypatch):
    monkeypatch.setattr(lifecycle, "get_invokeai_torch_version_specs", lambda: [(">=", "9.0")])
    monkeypatch.setattr(components, "auto_detect_available_pytorch_type", lambda: "rocm10")
    monkeypatch.setattr(components, "find_pytorch_info_for_torch_requirement", lambda **_kwargs: None)
    monkeypatch.setattr(components, "get_pytorch_mirror_type", lambda **_kwargs: (_ for _ in ()).throw(AssertionError("should not fall back to version range")))

    assert components.get_pytorch_mirror_type_for_ivnokeai("rocm") == "rocm10"


def test_invokeai_rocm_fallback_uses_version_range_without_detected_multi_arch(monkeypatch):
    calls = []
    monkeypatch.setattr(lifecycle, "get_invokeai_torch_version_specs", lambda: [(">=", "9.0")])
    monkeypatch.setattr(lifecycle, "get_invokeai_require_torch_version", lambda: "9.0")
    monkeypatch.setattr(components, "auto_detect_available_pytorch_type", lambda: "cpu")
    monkeypatch.setattr(components, "find_pytorch_info_for_torch_requirement", lambda **_kwargs: None)
    monkeypatch.setattr(components, "get_pytorch_mirror_type", lambda torch_ver, device_type: calls.append((torch_ver, device_type)) or "fallback-dtype")

    assert components.get_pytorch_mirror_type_for_ivnokeai("rocm") == "fallback-dtype"
    assert calls == [("9.0", "rocm")]


def _patch_sync(monkeypatch, calls, xformers_installed):
    monkeypatch.setattr(lifecycle, "get_invokeai_require_torch_version", lambda: "2.7.0")
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: ("cu130", None))
    monkeypatch.setattr(components, "prepare_pytorch_install_info", lambda **kwargs: (None, None, {"TORCH": kwargs["pytorch_mirror_type"]}))
    monkeypatch.setattr(components, "get_pypi_mirror_config", lambda use_cn_mirror: {"PIP": str(use_cn_mirror)})
    monkeypatch.setattr(components, "get_pytorch_for_invokeai", lambda: "torch<3.0,>=2.7.0 torchvision")
    monkeypatch.setattr(components, "get_xformers_for_invokeai", lambda: "xformers>=0.0.28.post1")
    versions = {"invokeai": "6.14.2", "xformers": "0.0.31.post1" if xformers_installed else None}
    monkeypatch.setattr(components, "get_package_version_from_library", lambda name: versions.get(name))
    monkeypatch.setattr(components, "pip_install", lambda *args, **kwargs: calls.append(("pip", args)))
    monkeypatch.setattr(components, "run_cmd", lambda command: calls.append(("run", command)))


def test_invokeai_sync_upgrade_passes_upgrade_to_pytorch_install(monkeypatch):
    calls = []
    _patch_sync(monkeypatch, calls, xformers_installed=True)
    monkeypatch.setattr(components, "install_pytorch", lambda **kwargs: calls.append(("pytorch", kwargs["torch_package"], kwargs["custom_env"])))

    components.sync_invokeai_component(device_type="cuda", upgrade=True, use_pypi_mirror=False, use_uv=True)

    assert calls[0] == ("pytorch", "torch<3.0,>=2.7.0 torchvision xformers>=0.0.28.post1 --upgrade", {"TORCH": "cu130"})
    assert calls[1] == ("pip", ("invokeai==6.14.2",))
    assert not any(call[0] == "run" for call in calls)


def test_invokeai_sync_without_upgrade_keeps_installed_pytorch(monkeypatch):
    calls = []
    _patch_sync(monkeypatch, calls, xformers_installed=True)
    monkeypatch.setattr(components, "install_pytorch", lambda **kwargs: calls.append(("pytorch", kwargs["torch_package"])))

    components.sync_invokeai_component(device_type="cuda", use_pypi_mirror=False, use_uv=True)

    assert calls[0] == ("pytorch", "torch<3.0,>=2.7.0 torchvision xformers>=0.0.28.post1")


def test_invokeai_sync_upgrade_removes_stale_xformers_when_xformers_install_fails(monkeypatch):
    calls = []
    _patch_sync(monkeypatch, calls, xformers_installed=True)

    def fake_install_pytorch(**_kwargs):
        raise RuntimeError("no matching xformers")

    monkeypatch.setattr(components, "install_pytorch", fake_install_pytorch)
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"])))

    components.sync_invokeai_component(device_type="cuda", upgrade=True, use_pypi_mirror=False, use_uv=True)

    assert calls[0] == ("pytorch_fallback", "torch<3.0,>=2.7.0 torchvision --upgrade")
    assert calls[1][0] == "run"
    assert calls[1][1][1:] == ["-m", "pip", "uninstall", "xformers", "-y"]
    assert Path(calls[1][1][0]).name.startswith("python")


def test_invokeai_update_forwards_upgrade_to_sync(monkeypatch):
    calls = []
    monkeypatch.setattr(components, "pip_install", lambda *args, **kwargs: calls.append(("pip", args)))
    monkeypatch.setattr(components, "sync_invokeai_component", lambda **kwargs: calls.append(("sync", kwargs)))
    monkeypatch.setattr(lifecycle, "get_env_pytorch_type", lambda: "cuda")

    lifecycle.update_invokeai(use_pypi_mirror=False, use_uv=True)

    assert calls == [
        ("pip", ("invokeai", "--no-deps", "--upgrade")),
        ("sync", {"device_type": "cuda", "upgrade": True, "use_pypi_mirror": False, "use_uv": True, "force_reinstall_pytorch": False}),
    ]


def test_invokeai_sync_adds_device_all_and_skips_xformers_for_amd_multi_arch(monkeypatch):
    calls = []
    _patch_sync(monkeypatch, calls, xformers_installed=True)
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: ("rocm7", None))
    monkeypatch.setattr(components, "install_pytorch", lambda **_kwargs: (_ for _ in ()).throw(AssertionError("xformers should not be attempted")))
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"], kwargs["custom_env"])))

    components.sync_invokeai_component(device_type="rocm", upgrade=True, use_pypi_mirror=False, use_uv=True)

    assert calls[0] == ("pytorch_fallback", "torch[device-all]<3.0,>=2.7.0 torchvision[device-all] --upgrade", {"TORCH": "rocm7"})
    # 旧版 xFormers 与升级后的 PyTorch 不兼容, 需要卸载
    assert calls[1][0] == "run"
    assert calls[1][1][1:] == ["-m", "pip", "uninstall", "xformers", "-y"]
    assert calls[2] == ("pip", ("invokeai==6.14.2",))


def test_invokeai_sync_skips_xformers_without_removing_on_fresh_install(monkeypatch):
    calls = []
    _patch_sync(monkeypatch, calls, xformers_installed=False)
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: ("rocm10", None))
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"])))

    components.sync_invokeai_component(device_type="rocm", use_pypi_mirror=False, use_uv=True)

    assert calls == [
        ("pytorch_fallback", "torch[device-all]<3.0,>=2.7.0 torchvision[device-all]"),
        ("pip", ("invokeai==6.14.2",)),
    ]


def test_invokeai_sync_pins_selected_rocm_multi_arch_entry(monkeypatch):
    calls = []
    selected = {
        "name": "Torch 2.15.0 (ROCm 10.2.0)",
        "dtype": "rocm10",
        "torch_ver": "torch[device-all]==2.15.0+rocm10.2.0 torchvision[device-all]==0.29.2+rocm10.2.0 torchaudio==2.11.1+rocm10.2.0",
    }
    _patch_sync(monkeypatch, calls, xformers_installed=False)
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: ("rocm10", selected))
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"], kwargs["custom_env"])))

    components.sync_invokeai_component(device_type="rocm", use_pypi_mirror=False, use_uv=True)

    assert calls[0] == (
        "pytorch_fallback",
        "torch[device-all]==2.15.0+rocm10.2.0 torchvision[device-all]==0.29.2+rocm10.2.0 torchaudio==2.11.1+rocm10.2.0",
        {"TORCH": "rocm10"},
    )


def test_invokeai_sync_pins_selected_official_rocm_entry(monkeypatch):
    calls = []
    selected = {
        "name": "Torch 2.16.0 (ROCm 10.1)",
        "dtype": "rocm10.1",
        "torch_ver": "torch==2.16.0+rocm10.1 torchvision==0.29.2+rocm10.0 torchaudio==2.11.1+rocm10.0",
    }
    _patch_sync(monkeypatch, calls, xformers_installed=False)
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: ("rocm10.1", selected))
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"], kwargs["custom_env"])))

    components.sync_invokeai_component(device_type="rocm", use_pypi_mirror=False, use_uv=True)

    assert calls[0] == (
        "pytorch_fallback",
        "torch==2.16.0+rocm10.1 torchvision==0.29.2+rocm10.0 torchaudio==2.11.1+rocm10.0",
        {"TORCH": "rocm10.1"},
    )


def test_invokeai_sync_passes_selected_entry_to_extras(monkeypatch):
    calls = []
    selected = {
        "name": "Torch 2.15.0 (ROCm 10.2.0)",
        "dtype": "rocm10",
        "torch_ver": "torch[device-all]==2.15.0+rocm10.2.0 torchvision[device-all]==0.29.2+rocm10.2.0 torchaudio==2.11.1+rocm10.2.0",
    }
    _patch_sync(monkeypatch, calls, xformers_installed=False)
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: ("rocm10", selected))
    monkeypatch.setattr(components, "add_pytorch_package_extras", lambda packages, dtype, pytorch_info=None: calls.append((packages, dtype, pytorch_info)) or packages)
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"])))

    components.sync_invokeai_component(device_type="rocm", use_pypi_mirror=False, use_uv=True)

    assert calls[0] == (selected["torch_ver"], "rocm10", selected)


def test_invokeai_sync_auto_upgrades_official_rocm_to_multi_arch(monkeypatch):
    calls = []
    selected = {
        "name": "Torch 2.15.0 (ROCm 10.2.0)",
        "dtype": "rocm10",
        "torch_ver": "torch[device-all]==2.15.0+rocm10.2.0 torchvision[device-all]==0.29.2+rocm10.2.0 torchaudio==2.11.1+rocm10.2.0",
    }
    _patch_sync(monkeypatch, calls, xformers_installed=False)
    versions = {"invokeai": "6.14.2", "torch": "2.15.0+rocm10.0"}
    monkeypatch.setattr(components, "get_package_version_from_library", lambda name: versions.get(name))
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: ("rocm10", selected))
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"], kwargs["custom_env"])))

    components.sync_invokeai_component(device_type="rocm", upgrade=False, use_pypi_mirror=False, use_uv=True)

    assert calls[0] == (
        "pytorch_fallback",
        "torch[device-all]==2.15.0+rocm10.2.0 torchvision[device-all]==0.29.2+rocm10.2.0 torchaudio==2.11.1+rocm10.2.0 --upgrade",
        {"TORCH": "rocm10"},
    )


def test_invokeai_sync_skips_downgrade_from_newer_official_rocm(monkeypatch):
    calls = []
    selected = {
        "name": "Torch 2.15.0 (ROCm 10.2.0)",
        "dtype": "rocm10",
        "torch_ver": "torch[device-all]==2.15.0+rocm10.2.0 torchvision[device-all]==0.29.2+rocm10.2.0 torchaudio==2.11.1+rocm10.2.0",
    }
    official = {
        "name": "Torch 2.16.0 (ROCm 10.1)",
        "dtype": "rocm10.1",
        "torch_ver": "torch==2.16.0+rocm10.1 torchvision==0.29.2+rocm10.0 torchaudio==2.11.1+rocm10.0",
    }
    _patch_sync(monkeypatch, calls, xformers_installed=False)
    versions = {"invokeai": "6.14.2", "torch": "2.16.0+rocm10.1"}
    monkeypatch.setattr(components, "get_package_version_from_library", lambda name: versions.get(name))
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: ("rocm10", selected))
    monkeypatch.setattr(components, "normalize_pytorch_version_suffix", lambda _suffix: "rocm10.1")
    monkeypatch.setattr(components, "find_latest_pytorch_info", lambda _dtype: official)
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"], kwargs["custom_env"])))

    components.sync_invokeai_component(device_type="rocm", upgrade=False, use_pypi_mirror=False, use_uv=True)

    assert calls[0] == (
        "pytorch_fallback",
        "torch==2.16.0+rocm10.1 torchvision==0.29.2+rocm10.0 torchaudio==2.11.1+rocm10.0",
        {"TORCH": "rocm10.1"},
    )


@pytest.mark.parametrize("mirror_type", ["cu132", "cu134"])
@pytest.mark.parametrize("xformers_installed", [False, True])
def test_invokeai_sync_skips_xformers_for_cuda_types_without_xformers(monkeypatch, mirror_type, xformers_installed):
    calls = []
    _patch_sync(monkeypatch, calls, xformers_installed=xformers_installed)
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: (mirror_type, None))
    monkeypatch.setattr(components, "install_pytorch", lambda **_kwargs: (_ for _ in ()).throw(AssertionError("xformers should not be attempted")))
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"], kwargs["custom_env"])))

    components.sync_invokeai_component(device_type="cuda", upgrade=True, use_pypi_mirror=False, use_uv=True)

    assert calls[0] == ("pytorch_fallback", "torch<3.0,>=2.7.0 torchvision --upgrade", {"TORCH": mirror_type})
    if xformers_installed:
        # 旧版 xFormers 与升级后的 PyTorch 不兼容, 需要卸载
        assert calls[1][0] == "run"
        assert calls[1][1][1:] == ["-m", "pip", "uninstall", "xformers", "-y"]
    assert calls[-1] == ("pip", ("invokeai==6.14.2",))


def test_invokeai_sync_force_reinstall_passes_force_reinstall_and_removes_stale_packages(monkeypatch):
    calls = []
    _patch_sync(monkeypatch, calls, xformers_installed=True)
    monkeypatch.setattr(components, "install_pytorch", lambda **kwargs: calls.append(("pytorch", kwargs["torch_package"])))
    monkeypatch.setattr(components, "uninstall_stale_pytorch_packages", lambda *packages: calls.append(("stale", packages)))

    components.sync_invokeai_component(device_type="cuda", use_pypi_mirror=False, use_uv=True, force_reinstall_pytorch=True)

    assert calls[0] == ("pytorch", "torch<3.0,>=2.7.0 torchvision xformers>=0.0.28.post1 --force-reinstall")
    assert calls[1] == ("stale", ("torch<3.0,>=2.7.0 torchvision", "xformers>=0.0.28.post1"))
    assert calls[2] == ("pip", ("invokeai==6.14.2",))
    assert not any(call[0] == "run" for call in calls)


def test_invokeai_sync_force_reinstall_without_xformers_marks_xformers_stale(monkeypatch):
    calls = []
    _patch_sync(monkeypatch, calls, xformers_installed=True)
    monkeypatch.setattr(components, "resolve_pytorch_install_target_for_ivnokeai", lambda _device_type: ("cpu", None))
    monkeypatch.setattr(components, "install_pytorch_with_fallback", lambda **kwargs: calls.append(("pytorch_fallback", kwargs["torch_package"], kwargs["force_reinstall"])))
    monkeypatch.setattr(components, "uninstall_stale_pytorch_packages", lambda *packages: calls.append(("stale", packages)))

    components.sync_invokeai_component(device_type="cpu", use_pypi_mirror=False, use_uv=True, force_reinstall_pytorch=True)

    assert calls[0] == ("pytorch_fallback", "torch<3.0,>=2.7.0 torchvision", True)
    assert calls[1] == ("stale", ("torch<3.0,>=2.7.0 torchvision",))


def test_reinstall_invokeai_pytorch_force_reinstalls_without_uninstall(monkeypatch):
    calls = []
    monkeypatch.setattr(components, "install_invokeai_component", lambda **kwargs: calls.append(("install", kwargs)))
    monkeypatch.setattr(components, "run_cmd", lambda command: calls.append(("run", command)))

    components.reinstall_invokeai_pytorch(device_type="cuda", use_pypi_mirror=False, use_uv=True)

    assert calls == [("install", {"device_type": "cuda", "use_pypi_mirror": False, "use_uv": True, "force_reinstall_pytorch": True})]
