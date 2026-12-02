#!/bin/sh
# Egress proxy entrypoint: refuse to start without an allowlist, send Squid's logs to stdout, run Squid in the
# foreground. The validator mounts the allowlist read-only at /etc/egress/allowed.txt (see squid.conf).
set -eu

LIST=/etc/egress/allowed.txt

if [ ! -s "${LIST}" ]; then
    echo "[egress-proxy] no allowlist at ${LIST}: refusing to start without one" >&2
    exit 1
fi
echo "[egress-proxy] allowing $(grep -c . "${LIST}") host entr(ies):" >&2
sed 's/^/[egress-proxy]   /' "${LIST}" >&2

: > /tmp/access.log
: > /tmp/cache.log
# tail inherits our already-open stdout, so a non-root user can write to it (a pipe cannot be reopened by path).
tail -q -n +1 -F /tmp/access.log /tmp/cache.log &

exec squid -N -f /etc/squid/squid.conf
