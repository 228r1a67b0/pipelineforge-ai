#!/usr/bin/env bash
# Put keys into Vault without showing them or saving them in shell history.
set -euo pipefail
cd "$(dirname "$0")"
set -a; . ./.env; set +a

put() {  # put PATH JSON
  curl -sf -H "X-Vault-Token: $VAULT_TOKEN" -d "{\"data\": $2}" "$VAULT_ADDR/v1/secret/data/$1" >/dev/null
}
read -rsp "Gemini API key: " GEMINI; echo
read -rsp "GitHub token (Enter to skip): " GH; echo
read -rsp "Snyk token (Enter to skip): " SNYK; echo
read -rp "App name [hello-service]: " APP
put pipegen "{\"GEMINI_API_KEY\": \"$GEMINI\", \"GITHUB_TOKEN\": \"$GH\"}"
[ -z "$SNYK" ] || put "ci/${APP:-hello-service}" "{\"SNYK_TOKEN\": \"$SNYK\"}"
echo "Stored in Vault."
