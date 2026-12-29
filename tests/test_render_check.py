# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The start-up check of the 3.1-newton sandbox: which drivers and which pictures it refuses."""

import importlib.util
import json
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
FOLDER = Path(__file__).resolve().parents[1] / "sandboxes" / "isaaclab" / "3.1-newton"
_spec = importlib.util.spec_from_file_location("render_check", FOLDER / "render_check.py")
render_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render_check)

# The shape of OVRTX's own bin/driver-requirements.json, with its comments.
REQUIREMENTS = """// comment
{ "rtx": { "linux-x86_64": [
    { "blocked": true, "min": {"major": 595, "minor": 0, "patch": 0}, "max": {"major": 595, "minor": 58, "patch": 3} },
    // another comment
    { "blocked": true, "max": {"major": 580, "minor": 95, "patch": 5} },
    { "blocked": false, "recommended": true, "max": {"major": 595, "minor": 58, "patch": 3} }
] } }
"""


@pytest.mark.parametrize(
    ("version", "allowed"),
    [("570.211.01", False), ("580.95.04", False), ("580.95.05", True), ("580.126.09", True), ("595.45.04", False),
     ("595.58.03", True), ("595.99.02", True), ("600.10", True)],
)
def test_a_driver_is_judged_by_the_renderers_own_list(tmp_path, version, allowed):
    path = tmp_path / "driver-requirements.json"
    path.write_text(REQUIREMENTS)
    problem = render_check.driver_problem(version, path)
    assert (problem is None) is allowed
    assert allowed or version in problem


def test_a_picture_with_a_missing_object_a_dark_frame_or_swapped_colors_is_refused():
    reference = np.array(json.loads((FOLDER / "render_reference.json").read_text()))
    assert reference.shape == (render_check.HEIGHT // render_check.TILE, render_check.WIDTH // render_check.TILE, 3)
    assert render_check.difference_problem(reference, reference) is None
    noise = np.random.default_rng(0).normal(0.0, 1.5, reference.shape)
    assert render_check.difference_problem(reference + noise, reference) is None

    assert render_check.difference_problem(np.zeros_like(reference), reference)
    assert render_check.difference_problem(reference[..., ::-1], reference)
    red = reference[..., 0] - reference[..., 1:].max(axis=-1)
    without_box = reference.copy()
    without_box[red > 60] = np.median(reference.reshape(-1, 3), axis=0)
    assert (red > 60).any() and render_check.difference_problem(without_box, reference)


def test_the_image_carries_the_files_that_lead_vulkan_and_egl_to_the_driver():
    folder = Path(__file__).resolve().parents[1] / "sandboxes" / "isaaclab" / "3.1-newton"
    dockerfile = (folder / "Dockerfile").read_text(encoding="utf-8")
    for name, target, library in (
        ("nvidia_vulkan_icd.json", "/etc/vulkan/icd.d/nvidia_icd.json", "libGLX_nvidia.so.0"),
        ("nvidia_egl_vendor.json", "/usr/share/glvnd/egl_vendor.d/10_nvidia.json", "libEGL_nvidia.so.0"),
    ):
        assert f"COPY {name} {target}\n" in dockerfile
        assert json.loads((folder / name).read_text(encoding="utf-8"))["ICD"]["library_path"] == library
