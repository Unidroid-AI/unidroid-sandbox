# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The step that adds compiled kernels to the 3.1-newton sandbox. Compiling needs a GPU and is not covered here."""

import importlib.util
import json
import subprocess
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "sandboxes" / "isaaclab" / "3.1-newton" / "kernels"
_spec = importlib.util.spec_from_file_location("compile_kernels", FOLDER / "compile_kernels.py")
compile_kernels = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(compile_kernels)


def write(folder, name, **row):
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(row))


def test_a_stage_gets_tasks_of_one_background(tmp_path):
    for name, background in (("1__a", "hall"), ("2__b", "studio"), ("3__c", "studio")):
        write(tmp_path / "tasks", name, task_id=name, layout=f"s{name[0]}", background=background)
    assert compile_kernels.one_group(tmp_path) == [("2__b", "s2"), ("3__c", "s3")]


def test_older_bundles_name_the_scene_in_the_file(tmp_path):
    write(tmp_path / "tasks", "a", task_id="a")
    write(tmp_path / "scenes", "a-hall", background="hall")
    assert compile_kernels.one_group(tmp_path) == [("a", "hall")]


def test_the_script_explains_itself():
    done = subprocess.run(["bash", str(FOLDER / "add_kernels.sh")], capture_output=True, text=True)
    assert done.returncode == 2 and "<benchmark folder>" in done.stderr
    assert subprocess.run(["bash", "-n", str(FOLDER / "add_kernels.sh")]).returncode == 0
