#!/usr/bin/env bash
# Crée ce que Terraform ne doit pas gérer : état distant, identités, Key Vault.
# Usage : LOCATION=francecentral VM_SIZE=Standard_B2als_v2 bash scripts/azure-bootstrap.sh OWNER/REPO
set -euo pipefail
REPO=$1
: "${LOCATION:?région autorisée par votre abonnement}" "${VM_SIZE:=Standard_B2als_v2}"
SSH_KEY=${SSH_KEY:-$HOME/.ssh/id_ed25519.pub}
[ -f "$SSH_KEY" ] || ssh-keygen -t ed25519 -f "${SSH_KEY%.pub}"

SUB=$(az account show --query id -o tsv)
TENANT=$(az account show --query tenantId -o tsv)
ME=$(az ad signed-in-user show --query id -o tsv)
SUFFIX=$(printf %s "$SUB$REPO" | sha256sum | cut -c1-8)   # stable : le script est relançable
RG_STATE=rg-taskapp-state RG_PROD=rg-taskapp-prod
SA=sttaskapp$SUFFIX KV=kv-taskapp-$SUFFIX DNS_LABEL=taskapp-$SUFFIX

for p in Compute Network Storage KeyVault ManagedIdentity; do
  az provider register -n "Microsoft.$p" --wait
done
az group create -n $RG_STATE -l "$LOCATION" -o none
az group create -n $RG_PROD -l "$LOCATION" -o none

role() { # rôle, principal, type, portée
  az role assignment create --role "$1" --assignee-object-id "$2" --assignee-principal-type "$3" --scope "$4" -o none
}

echo "== État Terraform (accès Entra ID uniquement, aucune clé partagée)"
az storage account create -n "$SA" -g $RG_STATE -l "$LOCATION" --sku Standard_LRS \
  --min-tls-version TLS1_2 --allow-blob-public-access false --allow-shared-key-access false -o none
SA_ID=$(az storage account show -n "$SA" -g $RG_STATE --query id -o tsv)
az storage account blob-service-properties update -n "$SA" -g $RG_STATE --enable-versioning true -o none
role "Storage Blob Data Contributor" "$ME" User "$SA_ID"

echo "== Identités managées (ne demandent pas de droits sur l'annuaire de l'école)"
az identity create -n id-github -g $RG_STATE -l "$LOCATION" -o none
az identity create -n id-vm-prod -g $RG_PROD -l "$LOCATION" -o none
GH_PID=$(az identity show -n id-github -g $RG_STATE --query principalId -o tsv)
VM_PID=$(az identity show -n id-vm-prod -g $RG_PROD --query principalId -o tsv)
sleep 20
role "Storage Blob Data Contributor" "$GH_PID" ServicePrincipal "$SA_ID"
role "Contributor" "$GH_PID" ServicePrincipal "$(az group show -n $RG_PROD --query id -o tsv)"

echo "== Confiance GitHub -> Azure (format de sujet immuable pour les dépôts récents)"
PREFIX=$(gh api "repos/$REPO/actions/oidc/customization/sub" --jq '.sub_claim_prefix // empty')
[ -n "$PREFIX" ] || PREFIX="repo:$REPO"
az identity federated-credential create --name github-main --identity-name id-github -g $RG_STATE \
  --issuer https://token.actions.githubusercontent.com \
  --subject "$PREFIX:ref:refs/heads/main" --audiences api://AzureADTokenExchange -o none
echo "Sujet OIDC : $PREFIX:ref:refs/heads/main"

echo "== Key Vault"
az keyvault show -n "$KV" -o none 2>/dev/null ||
  az keyvault create -n "$KV" -g $RG_PROD -l "$LOCATION" --enable-rbac-authorization true -o none
KV_ID=$(az keyvault show -n "$KV" --query id -o tsv)
role "Key Vault Secrets Officer" "$ME" User "$KV_ID"
role "Key Vault Secrets User" "$VM_PID" ServicePrincipal "$KV_ID"
echo "Propagation des rôles (90 s)"; sleep 90
az storage container create -n tfstate --account-name "$SA" --auth-mode login -o none
az keyvault secret show --vault-name "$KV" -n db-password -o none 2>/dev/null ||
  az keyvault secret set --vault-name "$KV" -n db-password --value "$(openssl rand -hex 24)" -o none

echo "== Variables GitHub (aucune n'est un secret)"
setv() { gh variable set "$1" -R "$REPO" -b "$2"; }
setv AZURE_CLIENT_ID "$(az identity show -n id-github -g $RG_STATE --query clientId -o tsv)"
setv AZURE_TENANT_ID "$TENANT"
setv AZURE_SUBSCRIPTION_ID "$SUB"
setv RG_STATE $RG_STATE
setv RG_PROD $RG_PROD
setv STATE_ACCOUNT "$SA"
setv KEY_VAULT "$KV"
setv DNS_LABEL "$DNS_LABEL"
setv VM_SIZE "$VM_SIZE"
setv ADMIN_CIDR "$(curl -s https://api.ipify.org)/32"
setv SSH_PUBLIC_KEY "$(cat "$SSH_KEY")"
setv ACME_EMAIL "$(git config user.email)"
echo "FQDN de production : $DNS_LABEL.$LOCATION.cloudapp.azure.com"
