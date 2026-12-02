# Unidroid egress proxy: the evaluation sandbox's only way out.
#
# The sandbox runs on a private Docker network with no gateway. The validator starts this image for one evaluation,
# mounts the platform's host allowlist at /etc/egress/allowed.txt and connects it to that network, so the sandbox can
# open HTTPS tunnels to listed hosts through it and reach nothing else. See squid.conf for the rules.
#
# Build from this directory (CI does this; validators pull the published digest):
#   docker build -t ghcr.io/unidroid-ai/egress-proxy:latest .
# The platform serves the digest to validators (an admin saves it on the Validator settings page):
# ghcr.io/unidroid-ai/egress-proxy@sha256:<digest>

ARG BASE_IMAGE=debian:12-slim
FROM ${BASE_IMAGE}

LABEL org.opencontainers.image.source="https://github.com/Unidroid-AI/unidroid-sandbox" \
      org.opencontainers.image.title="egress-proxy" \
      ai.unidroid.egress-proxy.port="3128"

USER root
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends squid ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && getent passwd proxy > /dev/null

COPY squid.conf /etc/squid/squid.conf
COPY --chmod=755 entrypoint.sh /entrypoint.sh

# Squid and the entrypoint run unprivileged; the validator also drops every capability and mounts / read-only.
USER proxy
EXPOSE 3128
# Healthy once Squid accepts a TCP connection. Not `squid -k check`: the entrypoint execs Squid as PID 1, and Squid
# refuses to signal PID 1 ("Bad PID file ... unreasonably small PID value: 1"), so that check can never pass. A bare
# connect sends no request, so it adds nothing to the access log the validator reads. (The ICMP pinger's "Unable to open
# any ICMP sockets" line in the log is expected with --cap-drop ALL and harmless: Squid does not use ICMP here.)
HEALTHCHECK --interval=2s --timeout=5s --start-period=3s --retries=5 \
    CMD ["bash", "-c", "exec 3<>/dev/tcp/127.0.0.1/3128"]
ENTRYPOINT ["/entrypoint.sh"]
