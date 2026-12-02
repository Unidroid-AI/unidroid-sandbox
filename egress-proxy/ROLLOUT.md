# Rolling out the sandbox egress allowlist

Order matters. Each step is safe on its own: until the last one, every sandbox still runs with `--network none`.

## 1. Find the hosts (spike, on a development box with Docker, GPU and internet)

Not on a client system. Use the 4090 or DGX_latest.

```bash
cd unidroid-sandbox/egress-proxy
docker build -t egress-proxy:dev .
./spike/learn.sh egress-proxy:dev <docker run arguments of the sandbox, ending with its image>   # header has an example
```

It prints the hosts the run contacted and the ones it refused. Check three things:

1. The run gets past the ground plane. If it still fails with `FileNotFoundError ... default_ground_plane.usda` while the
   proxy log shows no request, Kit does not use `HTTPS_PROXY`. Then add the proxy setting Kit does read (the
   `/exts/omni.client/...` proxy setting, or `omni.client.set_proxy`) to `sandboxes/isaaclab/*/entrypoint.sh`, using the
   `https_proxy` variable. Do not widen the network instead.
2. The hosts listed. Expect `omniverse-content-production.s3-us-west-2.amazonaws.com` (already seeded) and possibly
   `launcher-static.ov.nvidia.com` and one or more CloudFront hosts (`dxxxxxxxx.cloudfront.net`). List exact hosts only;
   the admin page refuses a bare `cloudfront.net`.
3. Then check the strict proxy: `UNIDROID_DOCKER_TESTS=1 python -m pytest tests/test_egress_proxy.py` in unidroid-sandbox
   builds the image and tests it for real (listed host reachable over HTTPS and by plain-HTTP GET/HEAD; unlisted host, IP
   literal, metadata address, other port, and POST/PUT over HTTP refused; a container on the private network has no
   other way out).

Afterwards you need not survey again for each new benchmark: a validator reports every host its proxy refused, and the
admin page lists them under Sandbox egress, Requested hosts (Allow, Ignore or Dismiss).

## 2. Platform

1. Deploy the backend (migration `0038_sandbox_egress_domains` creates the table and seeds the Omniverse asset host;
   `0039_sandbox_egress_requests` adds the table of hosts validators report as refused, plus `POST
   /v1/validator/egress/refused` and the `ignored` list). Both are additive: older validators keep working.
2. Admin page, Runtime, Sandbox egress: add each host from step 1, or let the validators bring them to you under
   Requested hosts after a first run (Allow what the benchmark needs; Ignore optional telemetry such as
   `opentelemetry.analytics.nvidiagrid.net`). Check the list digest shown there.
3. `GET /v1/validator/egress` with a validator key returns the hosts and the same digest.

## 3. Images

1. Run the `publish-egress-proxy` workflow in unidroid-sandbox. Note the digest it prints.
2. Release the sandbox images (the Isaac Lab one now carries contract `3`) and note the new sandbox digest.
3. Update each Isaac Lab challenge's `sandbox_image` to the new digest.

## 4. Validators

1. Release unidroid-subnet. Operators update and restart; they set nothing in `.env`. The proxy image comes from the
   platform, so the whole subnet switches together. `UNIDROID_SANDBOX_EGRESS_UPLINK` stays `bridge` unless the host's
   default bridge has no internet.
2. On the admin page, Validator settings, Sandbox egress proxy image, paste `ghcr.io/unidroid-ai/egress-proxy@sha256:<digest>`
   (the digest from step 3.1) and save. `GET /v1/validator/egress` now carries `proxy_image`, and validators that run
   the new release start using it on their next job. Until it is set, validators stay offline as before.
3. To change the proxy later, publish a new image and save its digest there. Validators have no setting for it.

## 5. Verify

Re-run the `animals_in_bin` evaluation. In the job log expect `sandbox egress: N host(s)`, `egress proxy ... allows N host(s)`,
the sandbox's `[sandbox] network: HTTPS only, through http://egress-proxy:3128`, and an `egress proxy log` section with
`TCP_TUNNEL/200` lines (and `TCP_MISS/200 GET http://...` for plain HTTP). If a job is deferred with
`the egress proxy refused host:443`, an admin opens Sandbox egress, Requested hosts, and allows that host (or ignores it
if the run does not need it, for example telemetry).

## Rollback

Clear the proxy image on the admin page (Validator settings), or pause every host (Sandbox egress). Either gives `--network none` again on every validator, with nothing to change on them, and no job is affected.
