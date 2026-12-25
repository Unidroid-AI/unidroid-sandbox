# Unidroid evaluation sandbox: Isaac Lab 3.1 + Newton (MJWarp) + OVRTX + isaac-eval's dependencies. No Isaac Sim.
#
# It runs the private benchmark and no miner code (the miner's brain runs in a separate container). It needs no
# network: everything is in this image or in the read-only mounts the validator provides at run time:
#
#   /src/eval         isaac-eval at the commit the challenge pins               (run from here, never from this image)
#   /src/task         the task package at the commit the challenge pins         (installed at start, offline)
#   /benchmark/<id>   the extracted private benchmark
#   /config           eval.yaml, the challenge's eval config, unchanged
#   /out              evaluation_result.json and sandbox_status.json are written here
#
# The mounts, exit codes and status file are those of ../6.1-3.0, so the validator runs both images the same way.
# brain-comm is part of this image, at the commit in versions.lock, and labelled with its commit and protocol.
#
# The layout follows Isaac Lab's docker/Dockerfile.kitless: packages are installed in a builder stage, and only the
# result is copied. The image name is ghcr.io/unidroid-ai/sandbox-isaaclab.
# Build from this directory (CI does this; validators pull the published digest):
#   set -a && . ./versions.lock && set +a
#   docker build -t ghcr.io/unidroid-ai/sandbox-isaaclab:3.1-newton \
#     --build-arg BASE_IMAGE --build-arg UV_IMAGE --build-arg ISAACLAB_REPO --build-arg ISAACLAB_COMMIT \
#     --build-arg BRAIN_COMM_REPO_URL --build-arg BRAIN_COMM_COMMIT --build-arg BRAIN_COMM_PROTOCOL \
#     --build-arg EVAL_REPO_URL --build-arg EVAL_REPO_COMMIT .
# BRAIN_COMM_PROTOCOL is PROTOCOL_VERSION at BRAIN_COMM_COMMIT; the build fails when the installed package differs.

ARG BASE_IMAGE
ARG UV_IMAGE
FROM ${UV_IMAGE} AS uv

FROM ${BASE_IMAGE} AS builder

ARG ISAACLAB_REPO=https://github.com/isaac-sim/IsaacLab.git
ARG ISAACLAB_COMMIT
ARG EVAL_REPO_URL=https://github.com/Unidroid-AI/isaac-eval.git
ARG EVAL_REPO_COMMIT
ARG BRAIN_COMM_REPO_URL=https://github.com/Unidroid-AI/brain-comm.git
ARG BRAIN_COMM_COMMIT
ARG BRAIN_COMM_PROTOCOL

# uv uses the system's Python. Its own download would leave a broken link in the final stage.
ENV VIRTUAL_ENV=/opt/isaaclab-venv \
    UV_PROJECT_ENVIRONMENT=/opt/isaaclab-venv \
    PATH=/opt/isaaclab-venv/bin:/usr/local/bin:/usr/bin:/bin \
    UV_PYTHON=/usr/bin/python3.12 \
    UV_PYTHON_PREFERENCE=only-system \
    UV_NO_CACHE=1 \
    UV_HTTP_RETRIES=12

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        build-essential ca-certificates cmake git python3 python3-dev \
    && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /usr/local/bin/uv

RUN test -n "${ISAACLAB_COMMIT}" || (echo "build with --build-arg ISAACLAB_COMMIT=<commit of Isaac Lab> (see versions.lock)" >&2; exit 1)

# Isaac Lab and its locked packages. --frozen installs exactly uv.lock. The extras are OVRTX and the video writer.
# --inexact keeps the seeded pip, which installs the task package at start.
RUN git init --quiet /isaac-lab \
    && git -C /isaac-lab remote add origin "${ISAACLAB_REPO}" \
    && GIT_LFS_SKIP_SMUDGE=1 git -C /isaac-lab fetch --quiet --depth 1 origin "${ISAACLAB_COMMIT}" \
    && GIT_LFS_SKIP_SMUDGE=1 git -C /isaac-lab checkout --quiet FETCH_HEAD \
    && test "$(git -C /isaac-lab rev-parse HEAD)" = "${ISAACLAB_COMMIT}" \
    && cd /isaac-lab \
    && uv venv --seed "${VIRTUAL_ENV}" \
    && uv sync --frozen --inexact --no-dev --extra ov --extra video \
    && rm -rf .git docs tests docker

# brain-comm at the commit in versions.lock, then the dependencies of isaac-eval, including udbench, which reads the
# benchmark bundle. The constraints keep every version from uv.lock. Of isaac-eval only the dependencies stay.
RUN test -n "${BRAIN_COMM_COMMIT}" && test -n "${BRAIN_COMM_PROTOCOL}" \
        || (echo "build with --build-arg BRAIN_COMM_COMMIT=<commit> --build-arg BRAIN_COMM_PROTOCOL=<PROTOCOL_VERSION> (see versions.lock)" >&2; exit 1) \
    && test -n "${EVAL_REPO_COMMIT}" || (echo "set EVAL_REPO_COMMIT in versions.lock" >&2; exit 1)
# UV_PYTHON names the environment here; the system Python set above would win over VIRTUAL_ENV.
RUN export UV_PYTHON="${VIRTUAL_ENV}/bin/python" \
    && mkdir -p /opt/unidroid \
    && uv pip freeze --exclude-editable | grep -E '^[A-Za-z0-9._-]+==' > /tmp/locked.txt \
    && uv pip install -c /tmp/locked.txt hatchling setuptools wheel \
        "git+${BRAIN_COMM_REPO_URL}@${BRAIN_COMM_COMMIT}" "git+${EVAL_REPO_URL}@${EVAL_REPO_COMMIT}" \
    && uv pip uninstall isaac-eval \
    && test "$(python -c 'import brain_comm; print(brain_comm.PROTOCOL_VERSION)')" = "${BRAIN_COMM_PROTOCOL}" \
    && uv pip freeze > /opt/unidroid/packages.lock \
    && ! grep -qiE '^isaacsim' /opt/unidroid/packages.lock

FROM ${BASE_IMAGE}

ARG BASE_IMAGE
ARG ISAACLAB_COMMIT
ARG EVAL_REPO_COMMIT
ARG BRAIN_COMM_COMMIT
ARG BRAIN_COMM_PROTOCOL

# HOME holds the shader, texture and Warp kernel caches; /tmp is mounted without execute permission. The last
# variable turns off the start-up report that OVRTX sends to NVIDIA.
ENV VIRTUAL_ENV=/opt/isaaclab-venv \
    PATH=/opt/isaaclab-venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    HOME=/root \
    LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ISAACLAB_PATH=/isaac-lab \
    UNIDROID_SANDBOX=1 \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=all \
    CUDA_MODULE_LOADING=LAZY \
    NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED=1

LABEL org.opencontainers.image.source="https://github.com/Unidroid-AI/unidroid-sandbox" \
      org.opencontainers.image.title="sandbox-isaaclab" \
      ai.unidroid.sandbox.engine="isaaclab" \
      ai.unidroid.sandbox.version="3.1-newton" \
      ai.unidroid.sandbox.contract="3" \
      ai.unidroid.brain-comm.commit="${BRAIN_COMM_COMMIT}" \
      ai.unidroid.brain-comm.protocol="${BRAIN_COMM_PROTOCOL}" \
      ai.unidroid.isaaclab.commit="${ISAACLAB_COMMIT}" \
      ai.unidroid.eval-deps.commit="${EVAL_REPO_COMMIT}"

USER root
WORKDIR /opt/unidroid

# The libraries that OVRTX and Warp load. git reads the commit of a mounted checkout.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates git libegl1 libgl1 libglib2.0-0 libgomp1 libopengl0 libpython3.12 libvulkan1 \
        libx11-6 libxext6 libxrender1 python3 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /opt/isaaclab-venv /opt/isaaclab-venv
COPY --from=builder /isaac-lab /isaac-lab
COPY --from=builder /opt/unidroid/packages.lock /opt/unidroid/packages.lock
# Docker's --gpus mounts the driver's libraries, but not these files. Without them Vulkan finds no driver.
COPY nvidia_vulkan_icd.json /etc/vulkan/icd.d/nvidia_icd.json
COPY nvidia_egl_vendor.json /usr/share/glvnd/egl_vendor.d/10_nvidia.json
COPY render_check.py render_reference.json /opt/unidroid/
COPY --chmod=755 entrypoint.sh /entrypoint.sh

# The container runs without capabilities, so root needs the mode bits. /opt/unidroid/build is the entrypoint's
# install copy.
RUN mkdir -p /root/.cache /opt/unidroid/build /src /benchmark /config /out \
    && chmod -R 777 /root/.cache /opt/unidroid/build /out

ENTRYPOINT ["/entrypoint.sh"]
