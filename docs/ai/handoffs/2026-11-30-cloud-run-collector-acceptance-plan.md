# Isolated Cloud Run collector acceptance plan

Status: prepared only; no cloud collector deployed. Production remains v0.6.3, and PR #294 remains draft. The accepted report exchange was tested at exact published runtime head `d6b805f697867618b2874d105b5a177d8f39619f`; CI 1117 passed seven jobs.

## Completed transport gate

The final bounded report request returned HTTP 200 with JSON/no-store; strict timestamp, slot, deadline, envelope and all four projected queries passed. The receiver held for 1,003 ms using the actual clock, with total exchange and validation 2,209 ms. Earlier scoped hosted tests established anonymous and wrong-token denial, and concurrent and sequential replay rejection. Validated rows were 0/1/0/1 for minute/day/results/rotation; zero rows are not proof of health. The cumulative authorized report/collector dispatch cap of 28 is exhausted. No new dispatch until separately authorized. The temporary Worker and identity were independently verified absent; scoped grants revoked. Actual DO namespace removal and billing remain unverified.

## Read-only preflight and local packaging

On the authoritative workstation, the clean exact-head source was copied into a private build context with nine runtime modules, a strict file allowlist, no deployment configuration, and no third-party application dependencies. Node 24 syntax checks passed. An official Linux/amd64 Node 24.19.0 bookworm-slim base manifest was resolved from the registry and pinned by digest. The prospective Dockerfile uses a non-root node user and defaults MONITOR_ACTIVE to false. The container has not been built, scanned, or pushed. The Docker CLI is present but its daemon is unavailable; Docker Desktop was not found at the standard path. No installation, build, or production registry access was performed.

A real loopback HTTP server using the exact collector modules with injected synthetic downstream responses passed 12 assertions: malformed method/path/body, wrong job header, stale schedule, zero downstream calls for invalid requests, successful preview with five simulated downstream calls and six findings, same-process duplicate denial, disabled mode with zero downstream calls, metadata denial, cross-job log rejection and unavailable report handling. Preview produced zero metric dispatches. This is application-level evidence only: platform IAM, actual metadata/Logging access, collector clock alignment and hosted metric transport remain unverified. A preview HTTP 200 can contain reportStatus unavailable; do not accept on HTTP status alone. Use separately verified scoped Logging and health evidence; the handler intentionally returns no raw observations.

## Isolation decision

The current account exposes three active projects; none is explicitly identified as a dedicated Watchtower staging project. No existing region-local Docker repository was staging-named. Do not assume another project or registry is authorized. Google documents per-view Logging IAM and service-level Cloud Run Invoker; the current CLI supports view IAM binding. Use a dedicated view restricted to the exact isolated refresh job, including source project, resource type, location and job ID. Never grant project-wide Logging Viewer. Google documents Project as the lowest grant level for Monitoring Metric Writer. A custom metric name prefix is not an IAM boundary. The current collector also requires the report identity and log view to belong to its configured project. Use a separately authorized isolated project with synthetic fixtures for metric-write tests; do not grant project-wide metric writes in the shared production project as a staging shortcut.

References:
- https://docs.cloud.google.com/logging/docs/logs-views
- https://docs.cloud.google.com/run/docs/authenticating/service-to-service
- https://docs.cloud.google.com/monitoring/access-control

## Next gate: read-only hosted collector preview

Requires explicit new bounded report/collector request capacity and authorization for the image build/isolated artifact path; no live actions are implied by this plan.

1. Build only the allowlisted exact source against the pinned base image using an approved local container runtime or a separately scoped build identity and isolated artifact repository. Enforce vulnerability and supply-chain checks; record immutable output digest. No default broad build identity, production artifact replacement or paid service upgrade.
2. Reverify baseline, staging name absence and actual cost boundary; prepare timed cleanup for test-created resources. Use a temporary Cloud Run service with IAM required, request-based CPU, min 0/max 1, concurrency 1, exact approved artifact, no public invoker, no production networking or schedules. Start inactive and keep MONITOR_WRITE=false throughout the preview.
3. Use distinct temporary scheduler caller, collector runtime and report-only identities. Grant only service-level Run Invoker to the scheduler caller and identity-level OpenID Token Creator on the report caller to the runtime. Scope Logging access to a dedicated exact-job view. Verify effective negative permissions, including no production service invocation, project-wide Logging read, metric write, access-token/signing authority on the report caller or other identities, and no persistent keys. Check inherited as well as direct permissions where possible; unresolved effective permissions block execution.
4. Use only isolated synthetic Scheduler/health evidence or an explicitly authorized read-only fixture. Verify log-view filter and exact view IAM. Independently validate permitted log retrieval, rejection of out-of-scope view access, positive and negative fixture evidence, actual service runtime clock and metadata token acquisition; no GIS-provider polling. No real recurring schedule or notifications.
5. Within the newly approved cumulative dispatch limit, validate platform IAM denial, exact caller, invalid route/schedule, disabled no-I/O, accepted read-only sample, bounded replay behavior and zero metric-write requests. Count the collector invocation and its downstream report request against the cap. Do not repeat completed transport-only tests unnecessarily. Require accepted report status plus independently verified log/health evidence, not HTTP 200 alone.
6. Remove only test-created resources, including temporary artifact if approved, grants, views, services, Workers and identities; verify production baseline, no residual invoker or project IAM references, namespace cleanup where feasible and actual incremental cost. No production modification.

## Later separate metric and production gates

Native metric writes need a separately authorized isolated project (or an independently reviewed alternative that provides a real permission boundary). Metric delivery, native incident opening/recovery, actual 15-minute absence, authenticated private dashboard, release and rollback acceptance, and production cutover remain separate gates. Preserve all existing approval, spending, provider-compliance and publication boundaries. Seven days of observed normal operation and actual cost before any separately approved retirement. The earlier CCE record was historical/needs-review; current owner-approved published revision remains unverified. No CCE update or publication is authorized.
