"""ROCm 选择策略测试"""

import pytest

from sd_webui_all_in_one.pytorch_manager import rocm_policy


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("rocm10.1", (10, 1)),
        ("rocm10.1.0", (10, 1)),
        ("ROCm7.14.1", (7, 14)),
        ("rocm10", (10, 0)),
        ("rocm6.4", (6, 4)),
        ("rocm", None),
        ("cu128", None),
    ],
)
def test_get_rocm_version_line(value, expected):
    assert rocm_policy.get_rocm_version_line(value) == expected


def test_rocm_dtype_classification():
    assert rocm_policy.is_official_rocm_dtype("rocm10.1") is True
    assert rocm_policy.is_official_rocm_dtype("rocm6.2.4") is True
    assert rocm_policy.is_official_rocm_dtype("rocm10.1.0") is False
    assert rocm_policy.is_official_rocm_dtype("rocm10") is False
    assert rocm_policy.is_multi_arch_rocm_dtype("rocm10") is True
    assert rocm_policy.is_multi_arch_rocm_dtype("rocm7") is True
    assert rocm_policy.is_multi_arch_rocm_dtype("rocm_win") is True
    assert rocm_policy.is_multi_arch_rocm_dtype("rocm10.1") is False


def test_get_rocm_multi_arch_type_rejects_too_old_versions():
    assert rocm_policy.get_rocm_multi_arch_type("rocm10.1.0") == "rocm10"
    assert rocm_policy.get_rocm_multi_arch_type("rocm9.0") == "rocm7"
    assert rocm_policy.get_rocm_multi_arch_type("rocm7.14.1") == "rocm7"
    assert rocm_policy.get_rocm_multi_arch_type("rocm6.4") is None
    assert rocm_policy.get_rocm_multi_arch_type("rocm6.4.1") is None


def test_resolve_rocm_source_dtype_by_platform():
    assert rocm_policy.resolve_rocm_source_dtype("rocm10.1", "linux") == "rocm10.1"
    assert rocm_policy.resolve_rocm_source_dtype("rocm10.1", "win32") == "rocm10"
    assert rocm_policy.resolve_rocm_source_dtype("rocm6.4", "win32") == "rocm6.4"
    assert rocm_policy.resolve_rocm_source_dtype("rocm10", "win32") == "rocm10"
    assert rocm_policy.resolve_rocm_source_dtype("cu128", "win32") == "cu128"


@pytest.mark.parametrize(
    ("current", "target", "expected"),
    [
        ("rocm10.1", "rocm10", True),
        ("rocm7.2", "rocm7", True),
        ("rocm7.2", "rocm10", False),
        ("rocm10", "rocm10", False),
        ("rocm10.1", "rocm10.2", False),
        ("cu130", "cu132", False),
    ],
)
def test_is_rocm_preferred_source_switch(current, target, expected):
    assert rocm_policy.is_rocm_preferred_source_switch(current, target) is expected


@pytest.mark.parametrize(
    ("torch_ver", "platform_tag", "expected"),
    [
        ("2.15.0", "linux", "rocm10"),
        ("2.15.0", "win32", "rocm10"),
        ("2.12.0", "linux", "rocm10"),
        ("2.8.0", "linux", "rocm7"),
        ("2.8.0", "win32", None),
        ("2.16.0", "linux", None),
    ],
)
def test_find_preferred_rocm_dtype_for_torch_version(torch_ver, platform_tag, expected):
    assert rocm_policy.find_preferred_rocm_dtype_for_torch_version(torch_ver, platform_tag) == expected


def test_find_latest_multi_arch_entry_for_rocm_line():
    linux_entry = rocm_policy.find_latest_multi_arch_entry_for_rocm_line((10, 1), "linux")
    win_entry = rocm_policy.find_latest_multi_arch_entry_for_rocm_line((10, 1), "win32")

    assert linux_entry is not None
    assert linux_entry["name"] == "Torch 2.15.0 (ROCm 10.1.0)"
    assert win_entry is not None
    assert win_entry["name"] == "Torch 2.15.0 (ROCm 10.1.0)"
    assert rocm_policy.find_latest_multi_arch_entry_for_rocm_line((10, 9), "linux") is None


def test_get_available_official_rocm_pytorch_types_uses_version_table():
    linux_types = rocm_policy.get_available_official_rocm_pytorch_types("linux")
    win_types = rocm_policy.get_available_official_rocm_pytorch_types("win32")

    assert "rocm7.14" in linux_types
    assert "rocm10.0" in linux_types
    assert "rocm10.1" in linux_types
    assert "rocm10.2" in linux_types
    assert "rocm3.7" not in linux_types
    assert win_types == []
