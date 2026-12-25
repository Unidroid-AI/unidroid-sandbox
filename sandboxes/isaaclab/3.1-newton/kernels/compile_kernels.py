"""Compile the Warp kernels of a task for every GPU generation that validators use.

Warp compiles its physics kernels when they are first launched, for the exact type of the GPU. That takes minutes in
every new container. This script runs a few steps of the task and compiles each kernel module also for the other
types. It needs one GPU, of any supported type. Run it through add_kernels.sh.

A stored kernel is only used when the hash of its source matches, so kernels of another task commit do no harm: Warp
compiles the changed modules again.
"""

import argparse
import importlib
import json
import os
import time
from pathlib import Path

ARCHS = (86, 89, 120)
"""RTX 30 / A6000, RTX 40 / L40 / 6000 Ada, RTX 50 / PRO 6000. OVRTX needs ray tracing cores, so A100 and H100 are out."""


def compile_for(archs) -> dict[str, int]:
    """From now on, compile each module for ``archs`` too. Returns a counter that grows with the work."""
    import warp
    from warp._src.context import Module

    count = {"modules": 0, "binaries": 0}
    original = Module._compile

    def compile_all(self, device=None, output_dir=None, output_name=None, output_arch=None, use_ptx=None, options=None):
        compiled = original(self, device, output_dir, output_name, output_arch, use_ptx, options)
        if device is not None and device.is_cuda:
            count["modules"] += 1
            for arch in archs:
                if arch != device.arch:
                    block_dim = options["block_dim"] if options else None
                    name = self._get_compile_output_name(None, arch, "", False, block_dim=block_dim)
                    count["binaries"] += original(self, None, output_dir, name, arch, False, options)
        return compiled

    Module._compile = compile_all
    # The driver of the validator may be older than Warp's compiler. A finished binary works on both.
    warp.config.cuda_output = "cubin"
    return count


def one_group(bundle: Path) -> list[tuple[str, str]]:
    """``(task, scene)`` pairs that share a background, so that they fit on one stage."""
    folder = bundle / "scenes" if (bundle / "scenes").is_dir() else bundle / "tasks"
    groups: dict[str, list[tuple[str, str]]] = {}
    for path in sorted(folder.glob("*.json")):
        row = json.loads(path.read_text())
        task = row.get("task_id") or path.stem.rsplit("-", 1)[0]
        scene = row.get("scene_id") or row.get("layout") or (path.stem.rsplit("-", 1)[1] if folder.name == "scenes" else task)
        groups.setdefault(row.get("background"), []).append((task, scene))
    return max(groups.values(), key=len)


def run_task(task: str, module: str, cfg_entry: str, bundle: Path, envs: int, steps: int) -> None:
    import gymnasium as gym
    import torch
    from isaaclab.app import launch_simulation

    scenes = one_group(bundle)[:envs]
    build = getattr(importlib.import_module(cfg_entry.split(":")[0]), cfg_entry.split(":")[1])
    importlib.import_module(module)
    cfg = build(*scenes[0], num_envs=len(scenes), scenes=scenes, bundle_path=str(bundle))
    launcher = argparse.Namespace(device="cuda:0", visualizer=["none"], enable_cameras=True, headless=True)
    with launch_simulation(cfg, launcher):
        env = gym.make(task, cfg=cfg).unwrapped
        env.reset(seed=0)
        for _ in range(steps):
            env.step(torch.zeros(env.action_space.shape, device=env.device))
        env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--task", default="Unidroid-FrankaTabletop-Envhub-Play-v0")
    parser.add_argument("--task-module", default="franka_tabletop.tasks")
    parser.add_argument("--cfg-entry", default="franka_tabletop.env_cfg:build_cfg")
    parser.add_argument("--envs", type=int, default=16)
    parser.add_argument("--steps", type=int, default=4)
    args = parser.parse_args()
    start = time.time()
    count = compile_for(ARCHS)
    run_task(args.task, args.task_module, args.cfg_entry, args.bundle, args.envs, args.steps)
    print(f"[kernels] {count['modules']} modules for sm_{', sm_'.join(map(str, ARCHS))} in {time.time() - start:.0f} s", flush=True)
    os._exit(0 if count["modules"] else 1)


if __name__ == "__main__":
    main()
