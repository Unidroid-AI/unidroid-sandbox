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

[**Website**](https://unidroid.ai) &nbsp;|&nbsp; [**Challenges**](https://unidroid.ai/challenges) &nbsp;|&nbsp; [**Docs**](https://unidroid.ai/docs) &nbsp;|&nbsp; [**Discord**](https://discord.gg/t9bffmszS4) &nbsp;|&nbsp; [**X**](https://x.com/UnidroidAI)

</div>

---

The image holds no evaluator. The validator mounts the pinned eval and task checkouts read-only, and the entrypoint
installs the task package offline. `brain-comm` is part of the image, at the commit in `versions.lock`.

Each challenge carries the image digest as its `sandbox_image`, next to the task and eval commits, so a new image
version needs no validator change. A tag is not a pin. The validator checks the digest against its allowlist
(`sandbox.image_pattern`), pulls it on demand and verifies it.

```
ghcr.io/unidroid-ai/sandbox-isaaclab@sha256:<digest of sandboxes/isaaclab/6.1-3.0>
ghcr.io/unidroid-ai/sandbox-isaaclab@sha256:<digest of sandboxes/isaaclab/3.1-newton, with kernels>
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
| `sandboxes/isaaclab/3.1-newton` | `ghcr.io/unidroid-ai/sandbox-isaaclab` (Newton and OVRTX, no Isaac Sim) |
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

`ai.unidroid.sandbox.contract` is `2` for MuJoCo and `3` for Isaac Lab. In both, the entrypoint doesn't install
brain-comm at start and the validator doesn't mount it. `3` adds that the sandbox may have HTTPS through the egress proxy
(next section). A `PROTOCOL_VERSION` change means a new sandbox digest, new brain images and new challenges.

`versions.lock` also holds `EVAL_REPO_COMMIT`, the commit whose dependencies are installed then removed. An empty value
resolves to the default branch's head SHA before the build, so the `ai.unidroid.eval-deps.commit` label is always a real
commit (pin it for reproducible builds). The challenge's `eval_commit` still selects the code that runs. Isaac Lab
`6.1-3.0` uses the Isaac Sim 6.1.0 binary from `nvcr.io` (`NEEDS_NGC=1`), not the public pip wheel.

## Publish

The egress proxy is published by `.github/workflows/publish-egress-proxy.yml` (by hand, or a tag such as
`egress-proxy-v1.0.0`). The log ends with its digest.

`.github/workflows/publish.yml` runs on a version tag (`v1.2.3`) or by hand. A manual run takes one sandbox, such as
`mujoco/4.0.0`; empty builds all.

- Isaac Lab needs the `NGC_API_KEY` repository secret and a runner with enough disk (set the `SANDBOX_RUNNER` variable if the default is too small). MuJoCo doesn't need either.
- The log ends with the line to use as the challenge's `sandbox_image`:

```
ghcr.io/unidroid-ai/sandbox-isaaclab@sha256:<64 hex chars>
```

### Isaac Lab 3.1: add the compiled kernels

`isaaclab/3.1-newton` needs no NGC login and no network at run time. Its physics kernels are compiled on the GPU at
first use, about five minutes in every new container. One more step, on any machine with an RTX GPU, adds them to the
published image for the RTX 30, 40 and 50 generations:

```bash
sandboxes/isaaclab/3.1-newton/kernels/add_kernels.sh <published image@digest> <task checkout> <benchmark folder> \
  ghcr.io/unidroid-ai/sandbox-isaaclab:3.1-newton-kernels
```

Push the result and use its digest as `sandbox_image`. Use the task commit that the challenge pins. A kernel is only
used when the hash of its source matches, so another commit costs time but cannot change a result.

## Network: none, or HTTPS (and read-only HTTP) to listed hosts through the egress proxy

A sandbox has no network of its own. Isaac Sim and Isaac Lab still fetch some assets by URL (the default ground plane
is a file on NVIDIA's asset server), so a validator can give a sandbox one narrow way out:

```
sandbox  --(private --internal network: no gateway, no DNS)-->  egress proxy  --CONNECT host:443-->  listed hosts
                                                                              --GET/HEAD host:80-->
```

- The hosts come from the platform: admins maintain them on the admin page (Runtime, Sandbox egress) and every
  validator reads the same list from `GET /v1/validator/egress`. Entries are exact host names; shared hosts such as
  `cloudfront.net` or `amazonaws.com`, IP addresses and ports are refused when they are added.
- The proxy is [`egress-proxy/`](egress-proxy): Squid, built and published by `publish-egress-proxy.yml` as
  `ghcr.io/unidroid-ai/egress-proxy@sha256:<digest>`. The platform names the digest to run (`proxy_image` in
  `GET /v1/validator/egress`), so validators have no setting for it and cannot drift apart. It tunnels `CONNECT` on port 443 to listed hosts and forwards plain-HTTP
  `GET`/`HEAD` on port 80 to them (some CDNs still publish `http://` asset URLs, so the sandbox image needs no change
  for them), and refuses everything else: other methods (no request bodies over plain HTTP), other ports, IP literals
  and any host that resolves to a private address.
- For each evaluation the validator writes the list into the job directory, starts a proxy and a private network, runs
  the sandbox with `HTTPS_PROXY`/`https_proxy` (and `HTTP_PROXY`, `NO_PROXY`) pointing at it, and removes both
  afterwards. The proxy's log goes into the job log; if the sandbox ends without a result and the proxy refused
  something, the validator defers the job instead of failing the miner. It also reports the refused hosts to the
  platform, where an admin sees them under Sandbox egress, Requested hosts, and can Allow or Ignore each one (an
  ignored host stays refused but never defers a job, which suits optional telemetry).
- An empty list, an unreadable list, or no proxy image (the platform names none) means
  `--network none`, as before. A validator
  that sets `sandbox.network` to a network of its own keeps full control and the proxy is not used.
- The tunnel is not inspected: the proxy checks the host named in `CONNECT`, not the SNI inside the TLS stream. Plain
  HTTP is cleartext, so a listed host is trusted for both. List only hosts you trust.

`egress-proxy/spike/learn.sh` surveys which hosts a run contacts, using a permissive copy of the proxy on a development
box. Use it to find the exact hosts to add on the admin page, and to check that the sandbox honours `HTTPS_PROXY`.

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
