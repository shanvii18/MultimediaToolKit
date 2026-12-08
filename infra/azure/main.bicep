// MultimediaToolKit API on Azure Container Apps (consumption plan) with Application Insights.
//
//   az deployment group create -g mtk-rg -f infra/azure/main.bicep -p image=ghcr.io/<owner>/mtk-backend:1.2.0-azure \
//      databaseUrl=<secret> signingSecret=<secret> allowedOrigins=https://<app>.vercel.app frontendUrl=https://<app>.vercel.app
//
// Cost guards (designed for the free allowances / Azure for Students credit, no credit card):
//   - Container Apps consumption plan, scale to zero (free monthly vCPU-second and GiB-second grant)
//   - Log Analytics daily cap ~0.16 GB (~5 GB/month, the free ingestion allowance); App Insights stores there
//   - public GHCR image: no Azure Container Registry needed

@description('Azure region.')
param location string = resourceGroup().location

@description('Name prefix for every resource.')
@minLength(3)
@maxLength(12)
param prefix string = 'mtk'

@description('Backend image, e.g. ghcr.io/<owner>/mtk-backend:1.2.0-azure (the -azure variant has the tracing package).')
param image string

@secure()
@description('PostgreSQL URL (e.g. Neon free tier).')
param databaseUrl string

@secure()
@description('At least 32 random characters (download URLs and JWTs).')
param signingSecret string

@description('Frontend origin(s) allowed by CORS, comma-separated.')
param allowedOrigins string

@description('Public frontend URL (password-reset links).')
param frontendUrl string

@description('Max replicas (each 1 vCPU / 2 GiB: Whisper + Kokoro need ~1.5 GB).')
@minValue(1)
@maxValue(5)
param maxReplicas int = 2

@description('Log Analytics daily ingestion cap in GB (0.16 ~ 5 GB/month free allowance).')
param dailyLogCapGb string = '0.16'

var tags = {
  project: 'multimediatoolkit'
  managedBy: 'bicep'
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs'
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
    workspaceCapping: {
      dailyQuotaGb: json(dailyLogCapGb)
    }
  }
}

resource insights 'Microsoft.Insights/components@2020-02-02' = {
  name: '${prefix}-insights'
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
    IngestionMode: 'LogAnalytics'
    SamplingPercentage: 50 // halve trace volume
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${prefix}-env'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-api'
  location: location
  tags: tags
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      secrets: [
        {
          name: 'database-url'
          value: databaseUrl
        }
        {
          name: 'signing-secret'
          value: signingSecret
        }
        {
          name: 'appinsights-connection'
          value: insights.properties.ConnectionString
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'api'
          image: image
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: [
            { name: 'ENVIRONMENT', value: 'production' }
            { name: 'AUTH_MODE', value: 'access_key' }
            { name: 'EMBEDDED_WORKER', value: 'true' }
            { name: 'DATABASE_URL', secretRef: 'database-url' }
            { name: 'SIGNING_SECRET', secretRef: 'signing-secret' }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights-connection' }
            { name: 'ALLOWED_ORIGINS', value: allowedOrigins }
            { name: 'FRONTEND_URL', value: frontendUrl }
            { name: 'STORAGE_BACKEND', value: 'local' }
            { name: 'STORAGE_DIR', value: '/tmp/storage' }
            { name: 'MODEL_CACHE_DIR', value: '/tmp/models' }
            { name: 'WHISPER_DEFAULT_MODEL', value: 'base' }
            { name: 'LOG_FORMAT', value: 'json' }
          ]
          probes: [
            {
              type: 'Startup'
              httpGet: { path: '/health', port: 8000 }
              periodSeconds: 5
              failureThreshold: 24 // up to 2 min for migrations + first start
            }
            {
              type: 'Liveness'
              httpGet: { path: '/health', port: 8000 }
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: { path: '/health/ready', port: 8000 }
              periodSeconds: 15
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0 // scale to zero when idle: no cost, a cold start on the next request
        maxReplicas: maxReplicas
        rules: [
          {
            name: 'http'
            http: {
              metadata: {
                concurrentRequests: '20'
              }
            }
          }
        ]
      }
    }
  }
}

output apiUrl string = 'https://${api.properties.configuration.ingress.fqdn}'
output appInsightsName string = insights.name
