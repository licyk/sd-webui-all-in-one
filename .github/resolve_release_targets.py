#!/usr/bin/env python
"""解析本次发布需要上传的发布目标。"""

import argparse
import fnmatch
import json
import subprocess
import sys
from pathlib import Path

TARGETS = [
    {
        "name": "SD-Trainer-Installer",
        "gh_tag": "sd_trainer_installer",
        "gt_id": 408873,
        "files": ["installer/sd_trainer_installer.ps1"],
    },
    {
        "name": "InvokeAI-Installer",
        "gh_tag": "invokeai_installer",
        "gt_id": 402883,
        "files": ["installer/invokeai_installer.ps1"],
    },
    {
        "name": "ComfyUI-Installer",
        "gh_tag": "comfyui_installer",
        "gt_id": 447269,
        "files": ["installer/comfyui_installer.ps1"],
    },
    {
        "name": "SD-WebUI-Installer",
        "gh_tag": "stable_diffusion_webui_installer",
        "gt_id": 452051,
        "files": ["installer/stable_diffusion_webui_installer.ps1"],
    },
    {
        "name": "Fooocus-Installer",
        "gh_tag": "fooocus_installer",
        "gt_id": 467150,
        "files": ["installer/fooocus_installer.ps1"],
    },
    {
        "name": "SD-Trainer-Script",
        "gh_tag": "sd_trainer_script_installer",
        "gt_id": 461216,
        "files": ["installer/sd_trainer_script_installer.ps1"],
    },
    {
        "name": "Qwen-TTS-WebUI-Installer",
        "gh_tag": "qwen_tts_webui_installer",
        "gt_id": 573107,
        "files": ["installer/qwen_tts_webui_installer.ps1"],
    },
    {
        "name": "RVC-Next-WebUI-Installer",
        "gh_tag": "rvc_next_webui_installer",
        "gt_id": 1184731,
        "files": ["installer/rvc_next_webui_installer.ps1"],
    },
    {
        "name": "Mizuoto-TTS-WebUI-Installer",
        "gh_tag": "mizuoto_tts_webui_installer",
        "gt_id": 1209015,
        "files": ["installer/mizuoto_tts_webui_installer.ps1"],
    },
    {
        "name": "Archive-Configs",
        "gh_tag": "archive",
        "gt_id": 435278,
        "files": ["installer/configure_env.bat", "installer/install_embed_python.ps1"],
    },
    {
        "name": "Notebooks",
        "gh_tag": "archive",
        "gt_id": 435278,
        "files": ["notebook/*.ipynb"],
    },
]
"""全部发布目标, 顺序与原有矩阵一致。"""


def changed_files(before: str, after: str) -> list[str]:
    """返回两次提交之间变更的文件路径。

    Args:
        before: 变更前的提交 SHA, 为空时表示无法比较。
        after: 变更后的提交 SHA。

    Returns:
        变更的文件路径列表。

    Raises:
        RuntimeError: git diff 执行失败时。
    """
    if not before or not after:
        return []
    result = subprocess.run(
        ["git", "diff", "--name-only", f"{before}...{after}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git diff failed: {result.stderr.strip()}")
    return [line for line in result.stdout.splitlines() if line.strip()]


def select_targets(paths: list[str]) -> list[dict]:
    """按变更路径筛选发布目标, 未提供路径时返回全部目标。

    Args:
        paths: 变更的文件路径, 为空时表示需要发布全部目标。

    Returns:
        需要发布的发布目标列表。
    """
    if not paths:
        return TARGETS
    selected = []
    for target in TARGETS:
        if any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in target["files"]):
            selected.append({**target, "files": "\n".join(target["files"])})
    return selected


def main() -> int:
    """输出发布目标矩阵。

    Returns:
        进程退出码。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", default="")
    parser.add_argument("--after", default="")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()

    try:
        paths = changed_files(args.before, args.after)
    except (RuntimeError, OSError) as error:
        # 无法比较变更时退化为全量发布, 避免漏发安装器
        print(f"{error}, releasing all targets", file=sys.stderr)
        paths = []

    selected = select_targets(paths)
    names = ", ".join(target["name"] for target in selected) or "无"
    print(f"发布目标: {names}", file=sys.stderr)

    matrix = json.dumps({"include": selected})
    if args.output is not None:
        args.output.write_text(json.dumps({"include": selected, "has_targets": bool(selected)}), encoding="utf-8")
    if args.github_output is not None:
        # 矩阵只能包含维度键, 守卫标志要单独输出, 否则会被当作矩阵维度
        with args.github_output.open("a", encoding="utf-8") as stream:
            stream.write(f"matrix={matrix}\n")
            stream.write(f"has_targets={'true' if selected else 'false'}\n")
    print(matrix)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
