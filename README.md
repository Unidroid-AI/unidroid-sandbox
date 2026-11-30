<div align="center">

<a href="https://unidroid.ai">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Unidroid-AI/.github/main/profile/assets/logo-horizontal-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/Unidroid-AI/.github/main/profile/assets/logo-horizontal-light.svg">
    <img alt="Unidroid" src="https://raw.githubusercontent.com/Unidroid-AI/.github/main/profile/assets/logo-horizontal-light.svg" width="320">
  </picture>
</a>

### unidroid-sandbox: evaluation sandbox images

One image per simulator engine and version. Validators pull them by digest.

[**Website**](https://unidroid.ai) &nbsp;|&nbsp; [**Challenges**](https://unidroid.ai/challenges) &nbsp;|&nbsp; [**Docs**](https://unidroid.ai/docs) &nbsp;|&nbsp; [**Discord**](https://discord.gg/eVXezJKjzc) &nbsp;|&nbsp; [**X**](https://x.com/UnidroidAI)

</div>

---

The image holds no evaluator. The validator mounts the pinned eval and task checkouts read-only, and the entrypoint
installs the task package offline. `brain-comm` is part of the image, at the commit in `versions.lock`.

Each challenge carries the image digest as its `sandbox_image`, next to the task and eval commits, so a new image
version needs no validator change. A tag is not a pin. The validator checks the digest against its allowlist
(`sandbox.image_pattern`), pulls it on demand and verifies it.

```
ghcr.io/unidroid-ai/sandbox-isaaclab@sha256:<digest of sandboxes/isaaclab/6.1-3.0>
ghcr.io/unidroid-ai/sandbox-mujoco@sha256:<digest of sandboxes/mujoco/4.0.0>
```

## Layout

```
sandboxes/<engine>/<version>/
├── Dockerfile
├── entrypoint.sh
└── versions.lock
```

| Directory | Image |
|---|---|
| `sandboxes/isaaclab/6.1-3.0` | `ghcr.io/unidroid-ai/sandbox-isaaclab` |
| `sandboxes/mujoco/4.0.0` | `ghcr.io/unidroid-ai/sandbox-mujoco` |

A new version or engine is a new directory with the same three files. The publish workflow finds it; the image name is
`sandbox-<engine>`.

## brain-comm

Every image carries two labels:

| Label | Value |
|---|---|
| `ai.unidroid.brain-comm.commit` | brain-comm commit installed in the image |
| `ai.unidroid.brain-comm.protocol` | `PROTOCOL_VERSION` at that commit |

`BRAIN_COMM_REF` in `versions.lock` (tag or full SHA, same as `brain-images/brain-comm.lock`) selects the commit.
The build fails if the installed package reports a different protocol than the label. The sandbox and the
challenge's brain image must have equal protocols, or the brain refuses `hello`. The backend checks this when a
challenge is saved, and the validator checks again before a run.

`ai.unidroid.sandbox.contract` is `2`: the entrypoint doesn't install brain-comm at start and the validator doesn't
mount it. A `PROTOCOL_VERSION` change means a new sandbox digest, new brain images and new challenges.

`versions.lock` also holds `EVAL_REPO_COMMIT`, the commit whose dependencies are installed then removed. An empty value
resolves to the default branch's head SHA before the build, so the `ai.unidroid.eval-deps.commit` label is always a real
commit (pin it for reproducible builds). The challenge's `eval_commit` still selects the code that runs. Isaac Lab
`6.1-3.0` uses the Isaac Sim 6.1.0 binary from `nvcr.io` (`NEEDS_NGC=1`), not the public pip wheel.

## Publish

`.github/workflows/publish.yml` runs on a version tag (`v1.2.3`) or by hand. A manual run takes one sandbox, such as
`mujoco/4.0.0`; empty builds all.

- Isaac Lab needs the `NGC_API_KEY` repository secret and a runner with enough disk (set the `SANDBOX_RUNNER` variable if the default is too small). MuJoCo doesn't need either.
- The log ends with the line to use as the challenge's `sandbox_image`:

```
ghcr.io/unidroid-ai/sandbox-isaaclab@sha256:<64 hex chars>
```

## Contract with the validator

The validator starts the container with no arguments and these mounts:

| Mount | What it is |
|---|---|
| `/src/eval` | Pinned eval package, read-only |
| `/src/task` | Pinned task package, read-only |
| `/benchmark/<id>` | Private benchmark, read-only |
| `/config/eval.yaml` | Challenge eval config, read-only |
| `/out` | `evaluation_result.json` and `sandbox_status.json` |

Environment: `UNIDROID_BENCHMARK_ID`, `UNIDROID_EVAL_TIMEOUT`.

| Exit | Meaning |
|---|---|
| `0` | Result file written |
| `1` | Evaluation produced nothing |
| `3` | GPU required but not visible |
| `4` | Install or mount failed |

It never exits `125`, `126` or `127`. Isaac Lab runs `/src/eval/isaac_eval/scripts/evaluate.py` through Isaac Lab's
Python. MuJoCo runs `/src/eval/scripts/evaluate.py` with its own Python and needs no GPU.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

Tests run the entrypoints with stubs. They don't build images or start a simulator.
