// Infrastructure du mini CRM : App Service + PostgreSQL + Key Vault + Application Insights.
// Déployée par GitHub Actions dans un groupe de ressources existant.

@description('Région Azure (par défaut celle du groupe de ressources).')
param location string = resourceGroup().location

@description('Région de l App Service (peut différer de la base si le quota manque dans la région principale).')
param appLocation string = location

@description('Niveau du plan App Service : B1 (environ 13 $/mois), S1, P0v3...')
param appServiceSku string = 'B1'

@description('Région de PostgreSQL (si le niveau choisi n est pas proposé dans la région principale).')
param pgLocation string = location

@description('Niveau PostgreSQL : Standard_B1ms (Burstable, le moins cher), Standard_B2s, Standard_D2ds_v5...')
param pgSku string = 'Standard_B1ms'

@description('Noms lisibles des applications clientes : client-id=CRM-MCP;client-id=CRM-ScreenPop')
param appNames string = ''

@description('ID client de l app registration CRM-Web (interface web). Vide = interface désactivée.')
param webClientId string = ''

@secure()
@description('Secret de CRM-Web (stocké dans Key Vault).')
param webClientSecret string = ''

@description('Préfixe des noms de ressources.')
param namePrefix string = 'crm'

@description('Tenant Entra ID qui émet les jetons.')
param azureTenantId string = subscription().tenantId

@description('ID d application (client) de l app registration CRM-API.')
param apiClientId string

@description('URI d ID d application de CRM-API, par exemple api://<client-id>.')
param apiAppIdUri string

@description('Identifiant administrateur PostgreSQL.')
param pgAdminUser string = 'crmadmin'

@secure()
@description('Mot de passe administrateur PostgreSQL (stocké ensuite dans Key Vault).')
param pgAdminPassword string

var suffix = uniqueString(resourceGroup().id)
var webAppName = '${namePrefix}-web-${suffix}'
var planName = '${namePrefix}-plan-${suffix}'
var pgServerName = '${namePrefix}-pg-${uniqueString(resourceGroup().id, pgLocation)}'
var keyVaultName = 'kv-${namePrefix}-${take(suffix, 13)}'
var logName = '${namePrefix}-log-${suffix}'
var insightsName = '${namePrefix}-ai-${suffix}'
var databaseName = 'crm'
var pgTier = startsWith(pgSku, 'Standard_B') ? 'Burstable' : (startsWith(pgSku, 'Standard_E') ? 'MemoryOptimized' : 'GeneralPurpose')

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: logName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource insights 'Microsoft.Insights/components@2020-02-02' = {
  name: insightsName
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
  }
}

resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: planName
  location: appLocation
  kind: 'linux'
  sku: { name: appServiceSku }
  properties: { reserved: true }
}

resource webApp 'Microsoft.Web/sites@2023-12-01' = {
  name: webAppName
  location: appLocation
  kind: 'app,linux'
  identity: { type: 'SystemAssigned' }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      appCommandLine: 'gunicorn -w 2 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000 app.main:app'
      alwaysOn: true
      ftpsState: 'Disabled'
      minTlsVersion: '1.2'
      healthCheckPath: '/health'
    }
  }
}

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  properties: {
    tenantId: azureTenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: false
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    accessPolicies: [
      {
        tenantId: azureTenantId
        objectId: webApp.identity.principalId
        permissions: { secrets: [ 'get', 'list' ] }
      }
    ]
  }
}

resource pgPasswordSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'pg-admin-password'
  properties: { value: pgAdminPassword }
}

resource webSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = if (!empty(webClientSecret)) {
  parent: keyVault
  name: 'web-client-secret'
  properties: { value: webClientSecret }
}

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: pgServerName
  location: pgLocation
  sku: { name: pgSku, tier: pgTier }
  properties: {
    version: '16'
    administratorLogin: pgAdminUser
    administratorLoginPassword: pgAdminPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
    network: { publicNetworkAccess: 'Enabled' }
    authConfig: { activeDirectoryAuth: 'Disabled', passwordAuth: 'Enabled' }
  }
}

// Autorise les services Azure (dont App Service) à joindre la base.
resource pgAllowAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: postgres
  name: 'AllowAzureServices'
  properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
}

resource pgDatabase 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: postgres
  name: databaseName
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
}

resource appSettings 'Microsoft.Web/sites/config@2023-12-01' = {
  parent: webApp
  name: 'appsettings'
  properties: {
    SCM_DO_BUILD_DURING_DEPLOYMENT: 'true'
    APPLICATIONINSIGHTS_CONNECTION_STRING: insights.properties.ConnectionString
    AZURE_TENANT_ID: azureTenantId
    API_CLIENT_ID: apiClientId
    API_APP_ID_URI: apiAppIdUri
    APP_NAMES: appNames
    PUBLIC_BASE_URL: 'https://${webApp.properties.defaultHostName}'
    WEB_CLIENT_ID: webClientId
    WEB_CLIENT_SECRET: empty(webClientSecret) ? '' : '@Microsoft.KeyVault(SecretUri=${keyVault.properties.vaultUri}secrets/web-client-secret)'
    PGHOST: postgres.properties.fullyQualifiedDomainName
    PGDATABASE: databaseName
    PGUSER: pgAdminUser
    PGPASSWORD: '@Microsoft.KeyVault(SecretUri=${pgPasswordSecret.properties.secretUri})'
  }
  dependsOn: [ pgDatabase, webSecret ]
}

output webAppName string = webApp.name
output webAppUrl string = 'https://${webApp.properties.defaultHostName}'
output postgresHost string = postgres.properties.fullyQualifiedDomainName
output keyVaultName string = keyVault.name
