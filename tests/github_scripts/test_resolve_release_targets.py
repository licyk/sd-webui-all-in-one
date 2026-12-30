"""发布目标解析脚本的行为契约。"""

import importlib.util
import json
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).parents[2] / ".github" / "resolve_release_targets.py"


SPEC = importlib.util.spec_from_file_location("resolve_release_targets", SCRIPT_PATH)


assert SPEC is not None and SPEC.loader is not None


resolve_release_targets = importlib.util.module_from_spec(SPEC)


sys.modules[SPEC.name] = resolve_release_targets


SPEC.loader.exec_module(resolve_release_targets)


def test_every_target_is_selected_without_a_diff():
    selected = resolve_release_targets.select_targets([])
    assert [target["name"] for target in selected] == [target["name"] for target in resolve_release_targets.TARGETS]


def test_only_the_changed_installer_is_selected():
    selected = resolve_release_targets.select_targets(["installer/comfyui_installer.ps1"])
    assert [target["name"] for target in selected] == ["ComfyUI-Installer"]
    assert selected[0]["gh_tag"] == "comfyui_installer"
    assert selected[0]["gt_id"] == 447269


def test_notebooks_use_a_glob_and_share_the_archive_release():
    selected = resolve_release_targets.select_targets(["notebook/sd_webui_all_in_one.ipynb"])
    assert [target["name"] for target in selected] == ["Notebooks"]
    assert selected[0]["gh_tag"] == "archive"
    assert selected[0]["files"] == "notebook/*.ipynb"


def test_archive_configs_need_both_shared_files():
    names = [target["name"] for target in resolve_release_targets.select_targets(["installer/configure_env.bat"])]
    assert names == ["Archive-Configs"]
    names = [target["name"] for target in resolve_release_targets.select_targets(["installer/install_embed_python.ps1"])]
    assert names == ["Archive-Configs"]


def test_unrelated_paths_select_nothing():
    assert resolve_release_targets.select_targets(["notebook/ruff.toml", "docs/index.md"]) == []


def test_multiple_changes_keep_matrix_order():
    paths = ["notebook/fooocus_colab.ipynb", "installer/fooocus_installer.ps1", "installer/sd_trainer_installer.ps1"]
    selected = resolve_release_targets.select_targets(paths)
    assert [target["name"] for target in selected] == ["SD-Trainer-Installer", "Fooocus-Installer", "Notebooks"]


def test_files_field_is_a_newline_joined_string_for_the_upload_scripts():
    selected = resolve_release_targets.select_targets(["installer/configure_env.bat"])
    assert selected[0]["files"] == "installer/configure_env.bat\ninstaller/install_embed_python.ps1"


def test_all_targets_cover_the_original_release_matrix():
    by_name = {target["name"]: target for target in resolve_release_targets.TARGETS}
    assert by_name["Qwen-TTS-WebUI-Installer"]["gt_id"] == 573107
    assert by_name["Mizuoto-TTS-WebUI-Installer"]["gt_id"] == 1209015
    assert by_name["RVC-Next-WebUI-Installer"]["gt_id"] == 1184731
    assert by_name["SD-WebUI-Installer"]["gh_tag"] == "stable_diffusion_webui_installer"
    assert by_name["SD-Trainer-Script"]["gh_tag"] == "sd_trainer_script_installer"
    assert len(by_name) == 11


def test_main_reports_has_targets_for_a_full_release(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(resolve_release_targets, "changed_files", lambda _before, _after: [])
    output = tmp_path / "matrix.json"
    github_output = tmp_path / "github_output"
    github_output.write_text("", encoding="utf-8")
    argv = sys.argv
    try:
        sys.argv = ["resolve_release_targets.py", "--before", "", "--after", "", "--output", str(output), "--github-output", str(github_output)]
        assert resolve_release_targets.main() == 0
    finally:
        sys.argv = argv
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["has_targets"] is True
    assert len(payload["include"]) == 11
    lines = github_output.read_text(encoding="utf-8").splitlines()
    assert lines[0] == 'matrix={"include": [' + ", ".join(json.dumps(target, ensure_ascii=False) for target in payload["include"]) + "]}"
    assert lines[1] == "has_targets=true"
    # 矩阵 JSON 只能带维度键, 守卫标志必须写在矩阵之外
    assert json.loads(lines[0].removeprefix("matrix=")) == {"include": payload["include"]}
    capsys.readouterr()


def test_main_reports_no_targets_when_nothing_releaseable_changed(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(resolve_release_targets, "changed_files", lambda _before, _after: ["notebook/ruff.toml"])
    output = tmp_path / "matrix.json"
    github_output = tmp_path / "github_output"
    github_output.write_text("", encoding="utf-8")
    argv = sys.argv
    try:
        sys.argv = ["resolve_release_targets.py", "--before", "aaa", "--after", "bbb", "--output", str(output), "--github-output", str(github_output)]
        assert resolve_release_targets.main() == 0
    finally:
        sys.argv = argv
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["has_targets"] is False
    assert payload["include"] == []
    lines = github_output.read_text(encoding="utf-8").splitlines()
    assert lines[0] == 'matrix={"include": []}'
    assert lines[1] == "has_targets=false"
    capsys.readouterr()


def test_main_falls_back_to_all_targets_when_git_is_unavailable(tmp_path, monkeypatch, capsys):
    def failing_run(*_args, **_kwargs):
        raise OSError("git missing")

    monkeypatch.setattr(resolve_release_targets.subprocess, "run", failing_run)
    output = tmp_path / "matrix.json"
    argv = sys.argv
    try:
        sys.argv = ["resolve_release_targets.py", "--before", "aaa", "--after", "bbb", "--output", str(output)]
        assert resolve_release_targets.main() == 0
    finally:
        sys.argv = argv
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["has_targets"] is True
    assert len(payload["include"]) == 11
    assert "releasing all targets" in capsys.readouterr().err


def test_changed_files_reads_the_three_dot_diff(monkeypatch):
    calls = []

    class Result:
        returncode = 0
        stdout = "installer/comfyui_installer.ps1\n\n"
        stderr = ""

    def fake_run(command, **_kwargs):
        calls.append(command)
        return Result()

    monkeypatch.setattr(resolve_release_targets.subprocess, "run", fake_run)
    assert resolve_release_targets.changed_files("aaa", "bbb") == ["installer/comfyui_installer.ps1"]
    assert calls == [["git", "diff", "--name-only", "aaa...bbb"]]


def test_changed_files_returns_nothing_without_both_revisions():
    assert resolve_release_targets.changed_files("", "bbb") == []
    assert resolve_release_targets.changed_files("aaa", "") == []
