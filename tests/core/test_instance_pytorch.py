"""设备和构建选择都使用真实目录。"""

import pytest

from sd_webui_all_in_one import instance_pytorch as torch
from sd_webui_all_in_one.package_analyzer import Requirement


def test_device_constraints_and_build_selection(monkeypatch):
    entries = [
        {"name": "old", "dtype": "cpu", "supported": True, "torch_ver": "torch==2.4.0+cpu torchvision==0.19.0+cpu", "xformers_ver": None},
        {"name": "new", "dtype": "cpu", "supported": True, "torch_ver": "torch==2.5.0+cpu torchvision==0.20.0+cpu", "xformers_ver": None},
    ]
    monkeypatch.setattr(torch, "export_pytorch_list", lambda: entries)
    monkeypatch.setattr(torch, "auto_detect_available_pytorch_type", lambda: "cpu")
    requirements = (Requirement.parse("torch>=2.4,<3"), Requirement.parse("torchvision<0.20"))
    choice = torch.resolve("device", "cpu", requirements)
    assert choice == torch.resolve("build", "old")
    with pytest.raises(ValueError):
        torch.resolve("build", "new", requirements)
    with pytest.raises(ValueError):
        torch.resolve("device", "cuda", requirements)
    actual = {"torch": "2.4.0+cpu", "torchvision": "0.19.0+cpu"}
    monkeypatch.setattr(torch, "inspect", lambda: actual)
    calls = []
    monkeypatch.setattr(torch, "install_pytorch_build", lambda *args: calls.append(args))
    assert torch.install(choice, use_uv=True, use_pypi_mirror=False) == actual
    assert not calls
    torch.install(choice, use_uv=False, use_pypi_mirror=True, force=True)
    assert calls == [(choice, True, False, True)]
    actual["torch"] = "2.4.0+cu124"
    with pytest.raises(RuntimeError, match="verification"):
        torch.install(choice, use_uv=True, use_pypi_mirror=False)


def test_device_catalog_disables_unsatisfiable_preview(monkeypatch):
    item = {"device_category": "cpu", "id": "cpu", "recommended": True, "details": {}}
    monkeypatch.setattr(torch, "pytorch_catalog", lambda _: {"items": [item]})
    monkeypatch.setattr(torch, "export_pytorch_list", lambda: [])
    monkeypatch.setattr(torch, "auto_detect_available_pytorch_type", lambda: "cpu")
    data = torch.catalog("device")
    assert not data["automatic_selection_available"]
    assert data["automatic_selection_preview"] is None
    assert not item["supported"] and item["details"]["reason"]
    with pytest.raises(ValueError):
        torch.resolve("build")
