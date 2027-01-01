#!/bin/bash
# Signs in to the running system, uploads a spreadsheet and checks the result.
set -euo pipefail

curl --silent --fail --retry 60 --retry-delay 2 --retry-all-errors \
  http://localhost:3000/api/v1/health
set -a && . ./.env && set +a
api=http://localhost:3000/api/v1
jq -n '{email: env.ADMIN_EMAIL, password: env.ADMIN_PASSWORD}' |
  curl --silent --fail --cookie-jar cookies --json @- "$api/auth/login" > /dev/null
id=$(curl --silent --fail --cookie cookies \
  --form files=@evaluation/dataset/synthetic/dev/csv-dev-02.csv "$api/documents" |
  jq --raw-output '.accepted[0].id')
for _ in $(seq 60); do
  status=$(curl --silent --fail --cookie cookies "$api/documents/$id" | jq -r .status)
  [ "$status" = completed ] && break
  sleep 2
done
echo "status: $status"
[ "$status" = completed ]
found=$(curl --silent --fail --cookie cookies "$api/invoices?document_id=$id" | jq .total)
echo "invoices: $found"
[ "$found" = 7 ]
