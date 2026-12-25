#!/bin/bash
# Unidroid sandbox entrypoint: install the pinned task package offline, run isaac-eval against the brain, report.
#
# It writes /out/sandbox_status.json so the validator can tell "this host could not run the sandbox" (stage gpu or
# install: never the miner's fault) from "the evaluation ran and produced nothing" (stage eval).
# Mounts, stages, exit codes and environment are those of the 6.1-3.0 sandbox.
#
# Exit status: 0 when /out/evaluation_result.json exists, whatever the simulator did on shutdown; otherwise 3 (no GPU,
# or a driver that OVRTX does not support or that renders wrongly), 4 (install failed), 5 (config/bundle mismatch
# before workers ran) or 1. Never 125-127: the validator reads those as "docker could not run the container".
#
# Environment (set by the validator):
#   UNIDROID_BENCHMARK_ID   id of the benchmark mounted at /benchmark/<id>
#   UNIDROID_EVAL_TIMEOUT   seconds the evaluation may run (default 7200)

set -u

OUT=/out
STATUS="${OUT}/sandbox_status.json"
RESULT="${OUT}/evaluation_result.json"
PY=("${UNIDROID_PYTHON:-/opt/isaaclab-venv/bin/python}")
BENCHMARK_ID="${UNIDROID_BENCHMARK_ID:-}"
EVAL_TIMEOUT="${UNIDROID_EVAL_TIMEOUT:-7200}"
BUILD=/opt/unidroid/build
RENDER_CHECK=/opt/unidroid/render_check.py

status() {  # status <stage> <code> <exit_code>
    printf '{"stage": "%s", "code": %s, "exit_code": %s}\n' "$1" "$2" "$3" > "${STATUS}"
    chmod 0644 "${STATUS}" 2> /dev/null || true
}

stop() {  # stop <stage> <exit status> <message>
    echo "[sandbox] $3" >&2
    status "$1" "$2" "$2"
    exit "$2"
}

rm -f "${RESULT}" "${STATUS}"

[[ "${BENCHMARK_ID}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]] || stop install 4 "UNIDROID_BENCHMARK_ID is missing or invalid"
[[ "${EVAL_TIMEOUT}" =~ ^[0-9]+$ ]] || stop install 4 "UNIDROID_EVAL_TIMEOUT is not a number"

echo "[sandbox] benchmark ${BENCHMARK_ID}, timeout ${EVAL_TIMEOUT}s"

# ---- 1. GPU
nvidia-smi > /dev/null 2>&1 || stop gpu 3 "no GPU is visible in the sandbox"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

# ---- 1b. Network: none, or HTTPS through the validator's egress proxy to the hosts the platform lists. An evaluation
#          needs none: the robot, the objects and the simulator are all local.
if [ -n "${HTTPS_PROXY:-${https_proxy:-}}" ]; then
    echo "[sandbox] network: HTTPS only, through ${HTTPS_PROXY:-${https_proxy}} (hosts the platform allows)"
else
    echo "[sandbox] network: none"
fi

# ---- 2. Everything the run needs must be mounted
[ -f /src/eval/isaac_eval/scripts/evaluate.py ] || stop install 4 "isaac-eval is not mounted at /src/eval"
[ -f /config/eval.yaml ] || stop install 4 "the eval config is not mounted at /config/eval.yaml"
[ -f "/benchmark/${BENCHMARK_ID}/manifest.yaml" ] || stop install 4 "the benchmark is not mounted at /benchmark/${BENCHMARK_ID}"
[ -d /src/task ] || stop install 4 "the pinned task package is not mounted at /src/task"

# ---- 2b. Rendering. A wrong image gives a policy a low score, which would look like the miner's fault. The first start
#          compiles shaders, which can take minutes.
timeout --kill-after=30 900 "${PY[@]}" "${RENDER_CHECK}" || stop gpu 3 "the renderer does not work correctly on this host"

# ---- 3. Install the pinned task package from a copy: no network, no dependencies, no build isolation. The mount is
#         read-only and pip builds in the source tree, so it works on a copy. brain-comm is part of the image.
rm -rf "${BUILD:?}"/*
cp -r /src/task "${BUILD}/task" || stop install 4 "could not copy the pinned task package"
"${PY[@]}" -m pip install --no-deps --no-build-isolation --no-index --no-cache-dir --quiet "${BUILD}/task" \
    || stop install 4 "installing the pinned task package failed"
"${PY[@]}" -c "import brain_comm" > /dev/null 2>&1 || stop install 4 "brain_comm is missing from the sandbox image"

# ---- 4. Evaluate. isaac-eval runs from the pinned mount. In `runtime: brain` it starts one simulator process per GPU
#         and connects to the brain sockets named by the config.
export PYTHONPATH="/src/eval${PYTHONPATH:+:${PYTHONPATH}}"
export ISAAC_EVAL_BUNDLE_DIR="/benchmark/${BENCHMARK_ID}"

# CUDA does not survive a fork, so workers need the 'spawn' start method. The bootstrap also re-routes argv so
# evaluate.py is __main__.
BOOTSTRAP="import multiprocessing, sys; multiprocessing.set_start_method('spawn', force=True); sys.argv = sys.argv[1:]; import runpy; runpy.run_path(sys.argv[0], run_name='__main__')"

# A non-zero exit after a successful run is common (`timeout` returns 124),
# so the exit code alone decides nothing: the result file does. (No `set -e` here: every step is checked on purpose.)
timeout --kill-after=60 "${EVAL_TIMEOUT}" "${PY[@]}" -c "${BOOTSTRAP}" /src/eval/isaac_eval/scripts/evaluate.py \
    --config /config/eval.yaml \
    --bundle-dir "${ISAAC_EVAL_BUNDLE_DIR}" \
    --output-dir "${OUT}/eval" \
    --result-path "${RESULT}"
EVAL_EXIT=$?

# ---- 5. Report
if [ ! -f "${RESULT}" ] && [ -f "${OUT}/eval/evaluation_result.json" ]; then
    cp "${OUT}/eval/evaluation_result.json" "${RESULT}"
fi
if [ -f "${RESULT}" ]; then
    chmod 0644 "${RESULT}"
    status eval 0 "${EVAL_EXIT}"
    echo "[sandbox] done (evaluation exit ${EVAL_EXIT}); result written"
    exit 0
fi
if [ "${EVAL_EXIT}" -eq 5 ]; then
    status config 5 "${EVAL_EXIT}"
    echo "[sandbox] evaluation config or benchmark bundle rejected before episodes ran (exit 5)" >&2
    exit 5
fi
status eval 0 "${EVAL_EXIT}"
echo "[sandbox] the evaluation ended without a result (exit ${EVAL_EXIT})" >&2
exit 1
