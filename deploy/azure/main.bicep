// Chapter 96 — Azure deployment sketch (NOT VALIDATED: no Azure CLI or `az bicep build` was run in the build environment).
// Resources: Log Analytics + Container Apps environment, control-plane and data-plane container apps, PostgreSQL
// Flexible Server with the pgvector extension allow-listed, Azure OpenAI with text-embedding-3-large and a chat
// deployment, Key Vault for secrets. Feature flags are plain environment variables (FF_*).
//
// Deploy (after review):  az deployment group create -g <rg> -f deploy/azure/main.bicep -p namePrefix=gov127 secretValue=<32+ chars>

@description('Short prefix for resource names (lowercase letters and digits, max 10).')
@minLength(3)
@maxLength(10)
param namePrefix string

@description('Azure region for all resources.')
param location string = resourceGroup().location

@description('Container image for both services, pushed to the registry below.')
param backendImage string = 'chapter96-backend:latest'

@description('Identity and service secrets are stored in Key Vault. Pass at least 32 characters.')
@secure()
param secretValue string

@description('Administrator login for PostgreSQL. The password is generated and stored in Key Vault.')
param pgAdmin string = 'govadmin'

@description('Azure OpenAI embedding deployment name. The model is text-embedding-3-large requested with 1536 dimensions.')
param embeddingDeployment string = 'text-embedding-3-large'

@description('Azure OpenAI chat deployment name used only when FF_AZURE_CHAT_ENABLED is true.')
param chatDeployment string = 'gpt-4o-mini'

@description('Feature flags. Set per revision in production.')
param ffAzureEmbeddingsEnabled bool = true
param ffAzureChatEnabled bool = false
param ffEnforceProductionGate bool = true

var suffix = uniqueString(resourceGroup().id)
var kvName = '${namePrefix}kv${suffix}'
var aoaiName = '${namePrefix}aoai${suffix}'
var pgName = '${namePrefix}pg${suffix}'
var acaEnvName = '${namePrefix}env${suffix}'

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${namePrefix}log${suffix}'
  location: location
  properties: { sku: { name: 'PerGB2018' }, retentionInDays: 90 }
}

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: kvName
  location: location
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
  }
}

resource identitySecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'identity-secret'
  properties: { value: secretValue }
}

resource aoai 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: aoaiName
  location: location
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: { customSubDomainName: aoaiName, publicNetworkAccess: 'Enabled' }
}

resource embeddingModel 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: aoai
  name: embeddingDeployment
  sku: { name: 'Standard', capacity: 30 }
  properties: { model: { format: 'OpenAI', name: 'text-embedding-3-large', version: '1' } }
}

resource chatModel 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: aoai
  name: chatDeployment
  sku: { name: 'Standard', capacity: 10 }
  properties: { model: { format: 'OpenAI', name: 'gpt-4o-mini', version: '2024-07-18' } }
  dependsOn: [ embeddingModel ]
}

resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: pgName
  location: location
  sku: { name: 'Standard_D2ds_v5', tier: 'GeneralPurpose' }
  properties: {
    version: '16'
    administratorLogin: pgAdmin
    administratorLoginPassword: secretValue
    storage: { storageSizeGB: 64 }
    backup: { backupRetentionDays: 14, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
  }
}

resource pgDatabase 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2023-12-01-preview' = {
  parent: pg
  name: 'governance'
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
}

// pgvector must be allow-listed before CREATE EXTENSION vector runs in migrate.
resource pgExtensions 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2023-12-01-preview' = {
  parent: pg
  name: 'azure.extensions'
  properties: { value: 'VECTOR', source: 'user-override' }
}

resource acaEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: acaEnvName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: logs.properties.customerId, sharedKey: logs.listKeys().primarySharedKey }
    }
  }
}

var sharedEnv = [
  { name: 'ENVIRONMENT', value: 'production' }
  { name: 'DEMO_IDENTITY_ENABLED', value: 'false' }
  { name: 'EMBEDDING_MODEL_ID', value: 'text-embedding-3-large' }
  { name: 'EMBEDDING_DIMENSIONS', value: '1536' }
  { name: 'AZURE_OPENAI_ENDPOINT', value: aoai.properties.endpoint }
  { name: 'AZURE_EMBEDDING_DEPLOYMENT', value: embeddingDeployment }
  { name: 'AZURE_CHAT_DEPLOYMENT', value: chatDeployment }
  { name: 'FF_AZURE_EMBEDDINGS_ENABLED', value: string(ffAzureEmbeddingsEnabled) }
  { name: 'FF_AZURE_CHAT_ENABLED', value: string(ffAzureChatEnabled) }
  { name: 'FF_ENFORCE_PRODUCTION_GATE', value: string(ffEnforceProductionGate) }
  { name: 'IDENTITY_SECRET', secretRef: 'identity-secret' }
  { name: 'SERVICE_SECRET', secretRef: 'identity-secret' }
]

resource controlPlane 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-control'
  location: location
  properties: {
    managedEnvironmentId: acaEnv.id
    configuration: {
      ingress: { external: true, targetPort: 8001 }
      secrets: [ { name: 'identity-secret', value: secretValue } ]
    }
    template: {
      containers: [
        {
          name: 'control-plane'
          image: backendImage
          command: [ 'uvicorn', 'app.control_plane.api:app', '--host', '0.0.0.0', '--port', '8001' ]
          env: concat(sharedEnv, [ { name: 'SERVICE_NAME', value: 'control-plane' }, { name: 'SEED_ON_START', value: 'false' } ])
          resources: { cpu: json('0.5'), memory: '1Gi' }
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 3 }
    }
  }
}

resource dataPlane 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-data'
  location: location
  properties: {
    managedEnvironmentId: acaEnv.id
    configuration: {
      ingress: { external: true, targetPort: 8000 }
      secrets: [ { name: 'identity-secret', value: secretValue } ]
    }
    template: {
      containers: [
        {
          name: 'data-plane'
          image: backendImage
          command: [ 'uvicorn', 'app.data_plane.api:app', '--host', '0.0.0.0', '--port', '8000' ]
          env: concat(sharedEnv, [ { name: 'SERVICE_NAME', value: 'data-plane' }, { name: 'INGEST_ON_START', value: 'false' } ])
          resources: { cpu: json('0.5'), memory: '1Gi' }
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 3 }
    }
  }
}

output controlPlaneFqdn string = controlPlane.properties.configuration.ingress.fqdn
output dataPlaneFqdn string = dataPlane.properties.configuration.ingress.fqdn
output embeddingEndpoint string = aoai.properties.endpoint
