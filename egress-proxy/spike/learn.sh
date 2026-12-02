#!/bin/bash
# Survey which hosts a sandbox run contacts, and whether the sandbox honours HTTPS_PROXY at all.
#
# Development boxes only (the 4090 or DGX_latest playground, never a client system). It runs the real egress proxy
# image with squid-learn.conf, which tunnels HTTPS to any public host and logs the target, puts a sandbox container
# on a private --internal network behind it, and prints the unique hosts afterwards. The result is the first
# allowlist for the platform's admin page. Add one entry per exact host; never a shared suffix such as cloudfront.net.
#
# Usage:
#   learn.sh <egress-proxy-image> <docker run arguments for the sandbox, ending with its image>
# For example, with the mounts the validator uses (see unidroid-subnet engine/runtime.py sandbox_command):
#   learn.sh ghcr.io/unidroid-ai/egress-proxy:latest --gpus all --cap-drop ALL --cap-add DAC_READ_SEARCH \
#       -e UNIDROID_BENCHMARK_ID=franka-tabletop-v13 -v ... ghcr.io/unidroid-ai/sandbox-isaaclab@sha256:...
#
# Reading the result:
#   * a host list: those are the hosts to allow (confirm each is needed by removing it and re-running);
#   * an empty list while the run still failed to download: the sandbox does not honour HTTPS_PROXY, so the proxy
#     approach needs a Kit setting for it (omni.client proxy) in the sandbox entrypoint before it can work.
set -u

[ $# -ge 2 ] || { sed -n '2,18p' "$0" >&2; exit 2; }
PROXY_IMAGE="$1"; shift
HERE="$(cd "$(dirname "$0")" && pwd)"
SUFFIX="$(date +%s)"
NET="unidroid-learn-net-${SUFFIX}"
PROXY="unidroid-learn-proxy-${SUFFIX}"
WORK="$(mktemp -d)"
trap 'docker rm -f "${PROXY}" > /dev/null 2>&1; docker network rm "${NET}" > /dev/null 2>&1; rm -rf "${WORK}"' EXIT

echo "." > "${WORK}/allowed.txt"   # the entrypoint needs a non-empty list; the learn config ignores it
docker network create --internal "${NET}" > /dev/null || exit 1
docker run -d --name "${PROXY}" --network bridge --cap-drop ALL --security-opt no-new-privileges \
    -v "${WORK}:/etc/egress:ro" -v "${HERE}/squid-learn.conf:/etc/squid/squid.conf:ro" "${PROXY_IMAGE}" > /dev/null || exit 1
docker network connect --alias egress-proxy "${NET}" "${PROXY}" || exit 1
for _ in $(seq 1 30); do
    [ "$(docker inspect --format '{{.State.Health.Status}}' "${PROXY}" 2> /dev/null)" = healthy ] && break
    sleep 1
done

URL="http://egress-proxy:3128"
docker run --rm --network "${NET}" \
    -e "http_proxy=${URL}" -e "https_proxy=${URL}" -e "HTTP_PROXY=${URL}" -e "HTTPS_PROXY=${URL}" \
    -e "no_proxy=localhost,127.0.0.1,::1" "$@"
STATUS=$?

echo
echo "=== sandbox exit ${STATUS}; hosts the run asked the proxy for ==="
docker logs "${PROXY}" 2>&1 | awk '/ CONNECT /{print $NF}' | sort | uniq -c | sort -rn
echo "=== plain-HTTP GET/HEAD the run made (the real proxy allows these to listed hosts, on port 80) ==="
docker logs "${PROXY}" 2>&1 | awk '/ (GET|HEAD) http:\/\//{print $NF}' | sort | uniq -c | sort -rn
echo "=== refused (private addresses, IP literals, other ports) ==="
docker logs "${PROXY}" 2>&1 | awk '/TCP_DENIED/{print $NF}' | sort -u
exit "${STATUS}"
