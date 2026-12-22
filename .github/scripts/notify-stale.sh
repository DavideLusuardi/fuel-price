#!/usr/bin/env bash
# Keeps one open issue per country whose data could not be updated.
# Env: STALE (JSON list of {code, name, error, fetched_at}), RUN_URL, OWNER, GH_REPO, GH_TOKEN.
set -euo pipefail

LABEL=stale-data
gh label create "$LABEL" --color d73a4a --description "A country's data could not be updated" --force

open=$(gh issue list --label "$LABEL" --state open --limit 100 --json number,title)

# Titles start with "[code]", which identifies the country.
jq -c '.[]' <<< "$STALE" | while read -r country; do
  code=$(jq -r .code <<< "$country")
  if jq -e --arg p "[$code] " 'any(.[]; .title | startswith($p))' <<< "$open" > /dev/null; then
    echo "$code: still failing, issue already open"
    continue
  fi
  body=$(jq -r --arg run "$RUN_URL" '
    "The data for \(.name) could not be updated. " +
    (if .fetched_at then "The app keeps showing the data fetched at \(.fetched_at)." else "The app has no data for it." end) +
    "\n\n```\n\(.error)\n```\n\nRun: \($run)\n\nThis issue is closed automatically when the source works again."' <<< "$country")
  gh issue create --label "$LABEL" --assignee "$OWNER" --body "$body" \
    --title "[$code] $(jq -r .name <<< "$country"): data could not be updated" < /dev/null
done

jq -r --argjson stale "$STALE" '
  .[] | (.title | capture("^\\[(?<c>[a-z]+)\\] ").c) as $c
  | select(any($stale[]; .code == $c) | not) | .number' <<< "$open" |
while read -r number; do
  gh issue close "$number" --comment "The data is updated again: $RUN_URL" < /dev/null
done
