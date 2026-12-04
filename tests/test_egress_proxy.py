# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The egress proxy's rules. Squid cannot run here, so the config is read for what must never change; the Docker test
at the end builds the image and exercises it for real. It runs only with UNIDROID_DOCKER_TESTS=1 (it needs Docker and
the internet) and is skipped otherwise.
"""

import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

PROXY = Path(__file__).resolve().parents[1] / "egress-proxy"
CONF = (PROXY / "squid.conf").read_text(encoding="utf-8")
LEARN = (PROXY / "spike" / "squid-learn.conf").read_text(encoding="utf-8")


def rules(text: str, directive: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if re.match(rf"^\s*{directive}\s", line)]


def test_every_request_that_matches_no_allow_is_refused():
    access = rules(CONF, "http_access")
    assert access[-1] == "http_access deny all"
    assert [r for r in access if r.startswith("http_access allow")] == [
        "http_access allow connect_method https_port allowed_hosts",
        "http_access allow read_method plain_http_port allowed_hosts",
    ]


def test_only_two_request_shapes_to_listed_names_can_reach_an_allow():
    """CONNECT on 443 and GET/HEAD on 80, both to a listed name, after every name/address refusal."""
    access = rules(CONF, "http_access")
    first_allow = next(i for i, r in enumerate(access) if r.startswith("http_access allow"))
    before = access[:first_allow]
    for must in ("http_access deny !allowed_hosts", "http_access deny ip_literal", "http_access deny private_v4",
                 "http_access deny private_v6"):
        assert must in before, must
    assert 'acl allowed_hosts dstdomain "/etc/egress/allowed.txt"' in CONF
    assert "acl https_port port 443" in CONF and "acl connect_method method CONNECT" in CONF
    assert "acl plain_http_port port 80" in CONF and "acl read_method method GET HEAD" in CONF


def test_plain_http_never_allows_a_method_that_carries_a_body():
    methods = [line for line in CONF.splitlines() if line.startswith("acl read_method")]
    assert methods == ["acl read_method method GET HEAD"]


def test_private_and_special_addresses_are_refused_even_for_a_listed_name():
    v4 = next(line for line in CONF.splitlines() if line.startswith("acl private_v4"))
    for net in ("10.0.0.0/8", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10"):
        assert net in v4, net  # 169.254.169.254 is the cloud metadata address
    v6 = next(line for line in CONF.splitlines() if line.startswith("acl private_v6"))
    for net in ("::1/128", "fc00::/7", "fe80::/10"):
        assert net in v6, net
    # Squid stores every IPv4 address as an IPv4-mapped one, so this range would refuse all IPv4 destinations.
    learn_v6 = next(line for line in LEARN.splitlines() if line.startswith("acl private_v6"))
    assert "::ffff:" not in v6 and "::ffff:" not in learn_v6


def test_it_is_not_a_cache_and_exposes_no_management_port():
    assert "cache deny all" in CONF
    for port in ("icp_port 0", "htcp_port 0", "snmp_port 0"):
        assert port in CONF
    assert "cache_peer" not in CONF and "ssl_bump" not in CONF


def test_the_healthcheck_probe_is_kept_out_of_the_access_log_but_not_out_of_the_rules():
    assert "acl health_probe src 127.0.0.1/32 ::1/128" in CONF
    log = next(line for line in CONF.splitlines() if line.startswith("access_log"))
    assert log.endswith("unidroid !health_probe")
    # The ACL is only for logging: it must never appear in an http_access rule (that would let loopback through).
    assert all("health_probe" not in rule for rule in rules(CONF, "http_access"))
    assert CONF.index("acl health_probe") < CONF.index("access_log")  # Squid reads the file top to bottom


def test_the_image_ships_the_strict_config_and_never_the_learn_config():
    dockerfile = (PROXY / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY squid.conf /etc/squid/squid.conf" in dockerfile
    assert "spike" not in dockerfile and "learn" not in dockerfile
    assert re.search(r"^USER proxy$", dockerfile, re.MULTILINE)
    assert "HEALTHCHECK" in dockerfile


def test_the_healthcheck_never_signals_squid_which_runs_as_pid_1():
    dockerfile = (PROXY / "Dockerfile").read_text(encoding="utf-8")
    check = next(line for line in dockerfile.splitlines() if line.strip().startswith("CMD ["))
    assert "squid" not in check and "/dev/tcp/127.0.0.1/3128" in check
    script = (PROXY / "entrypoint.sh").read_text(encoding="utf-8")
    assert "exec squid" in script  # PID 1: `squid -k ...` cannot work, whichever form the check takes


def test_the_entrypoint_refuses_to_start_without_an_allowlist():
    script = (PROXY / "entrypoint.sh").read_text(encoding="utf-8")
    assert '[ ! -s "${LIST}" ]' in script and "exit 1" in script
    assert "LIST=/etc/egress/allowed.txt" in script


def test_learn_mode_is_marked_and_keeps_the_private_address_rules():
    assert "LEARN MODE" in LEARN and "Never ship" in LEARN
    for rule in ("http_access deny private_v4", "http_access deny private_v6", "http_access deny ip_literal",
                 "http_access allow connect_method https_port", "http_access allow read_method plain_http_port",
                 "http_access deny all"):
        assert rule in LEARN


# ------------------------------------------------------------------ the real thing

DOCKER_TESTS = os.environ.get("UNIDROID_DOCKER_TESTS") == "1" and shutil.which("docker") is not None


def docker(*args: str, timeout: float = 600) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=False)


@pytest.fixture(scope="module")
def proxy(tmp_path_factory):
    suffix = uuid.uuid4().hex[:8]
    image, net, name = f"unidroid-egress-proxy-test:{suffix}", f"egress-test-net-{suffix}", f"egress-test-{suffix}"
    allow = tmp_path_factory.mktemp("allow")
    (allow / "allowed.txt").write_text("example.com\n.iana.org\n", encoding="utf-8")
    allow.chmod(0o755)
    (allow / "allowed.txt").chmod(0o644)
    built = docker("build", "-t", image, str(PROXY))
    assert built.returncode == 0, built.stderr
    try:
        assert docker("network", "create", "--internal", net).returncode == 0
        run = docker("run", "-d", "--name", name, "--network", "bridge", "--cap-drop", "ALL",
                     "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
                     "-v", f"{allow}:/etc/egress:ro", image)
        assert run.returncode == 0, run.stderr
        assert docker("network", "connect", "--alias", "egress-proxy", net, name).returncode == 0
        for _ in range(60):
            state = docker("inspect", "--format", "{{.State.Health.Status}}", name).stdout.strip()
            if state == "healthy":
                break
            time.sleep(1)
        else:
            pytest.fail("the proxy did not become healthy: " + docker("logs", name).stdout)
        yield net
    finally:
        docker("rm", "-f", name)
        docker("network", "rm", net)
        docker("rmi", "-f", image)


def through_proxy(net: str, *curl_args: str) -> subprocess.CompletedProcess:
    return docker("run", "--rm", "--network", net, "curlimages/curl:8.10.1", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
                  "--max-time", "20", "-x", "http://egress-proxy:3128", *curl_args, timeout=120)


@pytest.mark.skipif(not DOCKER_TESTS, reason="set UNIDROID_DOCKER_TESTS=1 (needs Docker and the internet)")
class TestProxyInDocker:
    def test_a_listed_host_and_its_subdomains_are_reachable(self, proxy):
        assert through_proxy(proxy, "https://example.com/").stdout == "200"
        assert through_proxy(proxy, "https://www.iana.org/").stdout in ("200", "301")

    def test_plain_http_get_and_head_to_a_listed_host_work(self, proxy):
        assert through_proxy(proxy, "http://example.com/").stdout == "200"
        assert through_proxy(proxy, "-I", "http://example.com/").stdout == "200"

    @pytest.mark.parametrize("curl_args", [
        ("https://example.org/",),  # a real host that is not listed
        ("https://1.1.1.1/",),  # an IP literal
        ("https://169.254.169.254/latest/meta-data/",),  # the cloud metadata address
        ("https://example.com:8443/",),  # a listed host on another port
        ("http://example.org/",),  # plain HTTP to a host that is not listed
        ("http://1.1.1.1/",),  # plain HTTP to an IP literal
        ("http://169.254.169.254/latest/meta-data/",),  # plain HTTP to the metadata address
        ("http://example.com:8080/",),  # plain HTTP to a listed host on another port
        ("-X", "POST", "-d", "secret=1", "http://example.com/"),  # plain HTTP with a body
        ("-X", "PUT", "-d", "secret=1", "http://example.com/"),
    ])
    def test_everything_else_is_refused(self, proxy, curl_args):
        done = through_proxy(proxy, *curl_args)
        assert done.stdout not in ("200", "301"), (curl_args, done.stdout, done.stderr)

    def test_the_sandbox_network_has_no_other_way_out(self, proxy):
        direct = docker("run", "--rm", "--network", proxy, "curlimages/curl:8.10.1", "-sS", "--max-time", "8",
                        "https://example.com/", timeout=60)
        assert direct.returncode != 0, "a container on the private network reached the internet without the proxy"
