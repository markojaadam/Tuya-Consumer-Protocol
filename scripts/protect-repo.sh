#!/usr/bin/env bash
# Apply the repository safeguards. Needs `gh` logged in as a repository admin.
# Safe to run again: existing rulesets are updated, not duplicated.
# On GitHub Free, rulesets work only once the repository is public.
set -euo pipefail

repo="${1:-markojaadam/Tuya-Consumer-Protocol}"
api="repos/$repo"
cd "$(dirname "$0")/.."

echo "== Actions: read-only token, listed actions only, approval for outside pull requests"
gh api -X PUT "$api/actions/permissions/workflow" \
  -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false
gh api -X PUT "$api/actions/permissions" -F enabled=true -f allowed_actions=selected
gh api -X PUT "$api/actions/permissions/selected-actions" \
  -F github_owned_allowed=true -F verified_allowed=false \
  -f 'patterns_allowed[]=astral-sh/setup-uv@*'
# GitHub accepts this setting only on public repositories.
if [ "$(gh api "$api" --jq .private)" = true ]; then
  echo "SKIPPED: approval for outside pull requests (run again once public)"
else
  gh api -X PUT "$api/actions/permissions/fork-pr-contributor-approval" \
    -f approval_policy=all_external_contributors
fi

echo "== Rulesets"
for file in .github/rulesets/*.json; do
  name=$(sed -n 's/^  "name": "\(.*\)",$/\1/p' "$file")
  id=$(gh api "$api/rulesets" --jq ".[] | select(.name == \"$name\") | .id")
  if [ -n "$id" ]; then
    gh api -X PUT "$api/rulesets/$id" --input "$file" --silent
  else
    gh api -X POST "$api/rulesets" --input "$file" --silent
  fi
  echo "applied: $name"
done

echo "== Who can push (review this: it should be only you)"
gh api "$api/collaborators" --jq '.[] | select(.permissions.push) | "collaborator: \(.login)"'
gh api "$api/keys" --jq '.[] | select(.read_only | not) | "deploy key with write access: \(.title)"'
