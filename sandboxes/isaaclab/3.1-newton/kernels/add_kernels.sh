#!/bin/bash
# Add compiled Warp kernels to a sandbox image, so that an evaluation does not spend minutes on compiling them.
#
#   ./add_kernels.sh <sandbox image> <task checkout> <benchmark folder> <new image name>
#
# Needs a machine with a GPU, because the kernels are found by running the task. The task checkout must be the commit
# the challenge pins. The benchmark only has to be one that this task can run, so use a public one.
set -euo pipefail
[ $# -eq 4 ] || { sed -n '2,8p' "$0" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
package=$(ls -d "$2"/source/*/ | head -1)
work=$(mktemp -d "${TMPDIR:-/tmp}/kernels.XXXXXX")
# The container writes as root, so it also has to open its files for deletion.
trap 'docker run --rm -v "$work:/w" --entrypoint chmod "$1" -R a+rwX /w; rm -rf "$work"' EXIT
mkdir -p "$work/warp" && chmod 777 "$work/warp"

docker run --rm --network none --gpus all --memory 32g --shm-size 8g -e ACCEPT_EULA=Y \
    -v "$here/compile_kernels.py:/compile_kernels.py:ro" -v "$(realpath "$package"):/task:ro" -v "$(realpath "$3"):/bundle:ro" \
    -v "$work/warp:/root/.cache/warp" -e PYTHONPATH=/task -e PYTHONDONTWRITEBYTECODE=1 -e FRANKA_TABLETOP_CACHE_DIR=/root/.cache/shapes \
    --entrypoint python "$1" /compile_kernels.py /bundle
# Sources and half-built folders are not needed to load a kernel.
docker run --rm -v "$work:/w" --entrypoint bash "$1" -c 'find /w/warp -name "*.cu" -delete; rm -rf /w/warp/*/*_p[0-9]*_t[0-9]*; chmod -R a+rX /w'
cp "$here/Dockerfile" "$work/Dockerfile"
docker build --build-arg SANDBOX="$1" -t "$4" "$work"
