<#
.SYNOPSIS
  Run the whole MultimediaToolKit stack on a local Kubernetes cluster (kind). Free; needs Docker running.

.DESCRIPTION
  1. creates the kind cluster "mtk" (infra/k8s/kind-config.yaml: ports 3000, 8000, 4566, 8025 on localhost)
  2. builds the backend and frontend images and loads them into the cluster (no registry needed)
  3. installs metrics-server (the HPAs need CPU metrics) and a CoreDNS rewrite for s3.localtest.me
  4. writes infra/k8s/secrets.env with random secrets if it does not exist (git-ignored)
  5. kubectl apply -k infra/k8s, waits for every rollout, then runs scripts/smoke_test.py against the API

  Install the tools once (Windows):  winget install Kubernetes.kind Kubernetes.kubectl
  Works with Windows PowerShell 5.1 and PowerShell 7 (pwsh on Linux/macOS too; CI uses it).

.EXAMPLE
  .\scripts\kind_up.ps1                 # create or update
  .\scripts\kind_up.ps1 -SkipBuild      # re-apply manifests only
  .\scripts\kind_up.ps1 -Down           # delete the cluster
#>
[CmdletBinding()]
param(
    [switch]$SkipBuild,
    [switch]$SkipSmokeTest,
    [switch]$Down,
    [string]$ClusterName = "mtk"
)

# "Continue", not "Stop": Windows PowerShell 5.1 turns any stderr line of a native command (kind prints
# "No kind clusters found." there) into a terminating error. Failures are caught by exit code in Invoke-Checked.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$K8s = Join-Path $Root "infra/k8s"
$MetricsServer = "https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.7.2/components.yaml"

function Invoke-Checked {
    param([string]$What, [scriptblock]$Command)
    Write-Host "==> $What" -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)" }
}

function New-RandomSecret([int]$Bytes = 32) {
    $buffer = New-Object byte[] $Bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    return ([Convert]::ToBase64String($buffer) -replace '[+/=]', '')
}

foreach ($tool in "docker", "kind", "kubectl") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool is not installed. Windows: winget install Kubernetes.kind Kubernetes.kubectl (Docker Desktop for docker)."
    }
}

if ($Down) {
    Invoke-Checked "Delete kind cluster $ClusterName" { kind delete cluster --name $ClusterName }
    return
}

docker info *> $null
if ($LASTEXITCODE -ne 0) { throw "Docker is not running. Start Docker Desktop and try again." }

# ---- 1. cluster ----
$clusters = @(kind get clusters 2>$null)
if ($clusters -notcontains $ClusterName) {
    Invoke-Checked "Create kind cluster $ClusterName" {
        kind create cluster --name $ClusterName --config (Join-Path $K8s "kind-config.yaml") --wait 120s
    }
} else {
    Write-Host "==> Cluster $ClusterName exists" -ForegroundColor Cyan
}
Invoke-Checked "Use context kind-$ClusterName" { kubectl config use-context "kind-$ClusterName" }

# ---- 2. images ----
if (-not $SkipBuild) {
    Invoke-Checked "Build backend image" { docker build -t mtk-backend:local (Join-Path $Root "backend") }
    Invoke-Checked "Build frontend image" {
        docker build -t mtk-frontend:local --build-arg API_PROXY_TARGET=http://backend:8000 (Join-Path $Root "frontend")
    }
    Invoke-Checked "Load images into the cluster" {
        kind load docker-image mtk-backend:local mtk-frontend:local --name $ClusterName
    }
}

# ---- 3. cluster add-ons ----
Invoke-Checked "Install metrics-server (for the HPAs)" { kubectl apply -f $MetricsServer }
# kind's kubelets use self-signed serving certificates.
$patch = '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
$args0 = kubectl -n kube-system get deployment metrics-server -o jsonpath="{.spec.template.spec.containers[0].args}"
if ($args0 -notmatch "kubelet-insecure-tls") {
    # Pass the JSON through a file: Windows PowerShell 5.1 strips the quotes from JSON given as an argument.
    $patchFile = New-TemporaryFile
    try {
        Set-Content -Path $patchFile -Value $patch -Encoding ascii
        Invoke-Checked "Allow metrics-server to scrape kind kubelets" {
            kubectl -n kube-system patch deployment metrics-server --type=json --patch-file $patchFile
        }
    } finally {
        Remove-Item $patchFile -Force
    }
}

# Pods resolve s3.localtest.me to the in-cluster S3 Service; browsers resolve it (public DNS) to 127.0.0.1:4566,
# which kind maps to the same Service. Presigned URLs are signed for that one host name, so both sides work.
$corefile = (kubectl -n kube-system get configmap coredns -o jsonpath="{.data.Corefile}") -join "`n"
# Anchored on the full name with its trailing dot: pods first try search-domain variants such as
# s3.localtest.me.default.svc.cluster.local, and an unanchored rule would answer those with a mismatched name,
# which resolvers reject ("bad address"). Older unanchored blocks from earlier runs are replaced.
$rewrite = @"
    rewrite stop {
        name regex ^s3\.localtest\.me\.$ s3.mtk.svc.cluster.local.
        answer name ^s3\.mtk\.svc\.cluster\.local\.$ s3.localtest.me.
    }
    ready
"@
$cleaned = $corefile -replace '(?m)^[ \t]*rewrite stop \{\n[^\n]*localtest[^\n]*\n[^\n]*\n[ \t]*\}\n', ''
$updated = $cleaned -replace "(?m)^\s*ready\s*$", $rewrite
if ($corefile -notmatch [regex]::Escape('name regex ^s3\.localtest\.me\.$')) {
    $tmp = New-TemporaryFile
    try {
        @{ apiVersion = "v1"; kind = "ConfigMap"; metadata = @{ name = "coredns"; namespace = "kube-system" }; data = @{ Corefile = $updated } } |
            ConvertTo-Json -Depth 5 | Set-Content -Path $tmp -Encoding utf8
        Invoke-Checked "Add CoreDNS rewrite for s3.localtest.me" { kubectl apply -f $tmp }
        Invoke-Checked "Restart CoreDNS" { kubectl -n kube-system rollout restart deployment coredns }
        Invoke-Checked "Wait for CoreDNS" { kubectl -n kube-system rollout status deployment coredns --timeout=120s }
    } finally {
        Remove-Item $tmp -Force
    }
}

# ---- 4. secrets ----
$secretsFile = Join-Path $K8s "secrets.env"
if (-not (Test-Path $secretsFile)) {
    $pg = New-RandomSecret 18
    @(
        "POSTGRES_PASSWORD=$pg"
        "DATABASE_URL=postgresql://postgres:$pg@postgres:5432/multimediatoolkit"
        "SIGNING_SECRET=$(New-RandomSecret)"
        "JWT_SECRET=$(New-RandomSecret)"
        "S3_ACCESS_KEY_ID=test"
        "S3_SECRET_ACCESS_KEY=test"
    ) | Set-Content -Path $secretsFile -Encoding ascii
    Write-Host "==> Wrote $secretsFile with random secrets (git-ignored)" -ForegroundColor Cyan
}

# ---- 5. app ----
Invoke-Checked "Apply infra/k8s" { kubectl apply -k $K8s }
Invoke-Checked "Wait for PostgreSQL" { kubectl -n mtk rollout status statefulset/postgres --timeout=600s }
foreach ($d in "redis", "s3", "mailpit") {
    Invoke-Checked "Wait for $d" { kubectl -n mtk rollout status "deployment/$d" --timeout=600s }
}
Invoke-Checked "Wait for the bucket" { kubectl -n mtk wait --for=condition=complete job/create-bucket --timeout=180s }
foreach ($d in "backend", "worker", "frontend") {
    # A changed image with the same tag needs a restart to be picked up.
    if (-not $SkipBuild) { kubectl -n mtk rollout restart "deployment/$d" | Out-Null }
    Invoke-Checked "Wait for $d" { kubectl -n mtk rollout status "deployment/$d" --timeout=300s }
}
kubectl -n mtk get pods,svc,hpa

if (-not $SkipSmokeTest) {
    $python = if (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "python3" }
    Invoke-Checked "Smoke test through the cluster" {
        & $python (Join-Path $Root "scripts/smoke_test.py") --api http://localhost:8000 --timeout 300 --out (Join-Path $Root "results/smoke_k8s.json")
    }
}

Write-Host ""
Write-Host "App:        http://localhost:3000" -ForegroundColor Green
Write-Host "API docs:   http://localhost:8000/docs" -ForegroundColor Green
Write-Host "Mail inbox: http://localhost:8025" -ForegroundColor Green
Write-Host "Autoscaling: kubectl -n mtk get hpa -w      Remove: .\scripts\kind_up.ps1 -Down"
