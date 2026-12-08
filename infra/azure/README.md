# Azure Container Apps + Application Insights (optional host)

Render stays the default free host. This is the Azure path, as code, for an Azure for Students subscription
(credit with no credit card). **It has not been deployed by the maintainers**; CI only checks that the template
compiles (`az bicep build`).

| Resource | Why | Cost guard |
|---|---|---|
| Container App `mtk-api` (1 vCPU, 2 GiB) | API + embedded worker from the public GHCR image `mtk-backend:<tag>-azure` | consumption plan, **min replicas 0** (free monthly grant), max 2 |
| Log Analytics workspace | container logs | **daily cap 0.16 GB** (~5 GB/month free ingestion), 30-day retention |
| Application Insights (workspace-based) | request traces, dependency timings (PostgreSQL, HTTP), exceptions | stored in the capped workspace, 50 % sampling |

Probes: startup and liveness on `/health`, readiness on `/health/ready` (database + storage).
Secrets (`DATABASE_URL`, `SIGNING_SECRET`, the App Insights connection string) are Container Apps secrets,
never plain environment values or files.

## Deploy
1. Publish images: push a tag `vX.Y.Z` (`.github/workflows/release.yml` → GHCR).
2. Configure OIDC and secrets as described at the top of `.github/workflows/deploy-azure.yml`.
3. *Actions → Deploy to Azure Container Apps → Run workflow* with the tag. The workflow deploys `main.bicep`
   and runs `scripts/smoke_test.py` against the new URL.

By hand: `az deployment group create -g mtk-rg -f infra/azure/main.bicep -p image=... databaseUrl=... ...`

## Tracing
The `-azure` image includes `azure-monitor-opentelemetry`. When `APPLICATIONINSIGHTS_CONNECTION_STRING` is set,
`app/core/telemetry.py` exports traces (health and metrics endpoints excluded); without it, or without the package,
nothing changes. Prometheus metrics and JSON logs work the same on every host.
