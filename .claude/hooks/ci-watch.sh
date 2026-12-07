#!/usr/bin/env bash
# Claude Code hook: tell Claude when GitHub CI fails.
#   ci-watch.sh session  SessionStart: report main's and open PRs' failed CI as context.
#   ci-watch.sh push     PostToolUse(Bash, asyncRewake): after a `git push`, watch the
#                        runs it started; exit 2 (wakes Claude) if one fails.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 0
WORKFLOW=CI

failed_jobs() { # run id -> "job1, job2"
  gh run view "$1" --json jobs \
    --jq '[.jobs[]|select(.conclusion=="failure")|.name]|join(", ")' 2>/dev/null
}

case "${1:-}" in
session)
  branches=$( { echo main; gh pr list --author @me --state open --json headRefName \
    --jq '.[].headRefName' 2>/dev/null; } | sort -u)
  report=""
  for b in $branches; do
    line=$(gh run list --workflow "$WORKFLOW" --branch "$b" --status completed --limit 1 \
      --json databaseId,conclusion,url,displayTitle \
      --jq '.[]|select(.conclusion=="failure")|"\(.databaseId) \(.url) \(.displayTitle)"' 2>/dev/null)
    [ -n "$line" ] || continue
    id=${line%% *}
    report+="- ${b}: ${line#* } (failed jobs: $(failed_jobs "$id"))"$'\n'
  done
  [ -n "$report" ] || exit 0
  msg="GitHub CI is failing. Diagnose with \`gh run view <id> --log-failed\` and fix it before other work, unless the user says otherwise:"$'\n'"$report"
  jq -n --arg m "$msg" '{hookSpecificOutput:{hookEventName:"SessionStart",additionalContext:$m}}'
  ;;
push)
  jq -r '.tool_input.command // ""' | grep -q 'git push' || exit 0
  start=$(date -u -v-30S +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -d '-30 sec' +%Y-%m-%dT%H:%M:%SZ)
  ids=""
  for _ in $(seq 1 18); do # a pushed run appears within seconds; give it 3 minutes
    sleep 10
    ids=$(gh run list --workflow "$WORKFLOW" --limit 10 --json databaseId,createdAt \
      --jq ".[]|select(.createdAt >= \"$start\")|.databaseId" 2>/dev/null)
    [ -n "$ids" ] && break
  done
  [ -n "$ids" ] || exit 0
  fail=""
  for id in $ids; do
    gh run watch "$id" -i 30 --exit-status >/dev/null 2>&1 && continue
    info=$(gh run view "$id" --json conclusion,url,headBranch \
      --jq '"\(.headBranch): \(.conclusion) \(.url)"' 2>/dev/null)
    case "$info" in *": failure "*) fail+="- $info (failed jobs: $(failed_jobs "$id"))"$'\n' ;; esac
  done
  [ -n "$fail" ] || exit 0
  echo "The CI run started by your push failed. Diagnose with \`gh run view <id> --log-failed\` and fix it:" >&2
  printf '%s' "$fail" >&2
  exit 2
  ;;
esac
exit 0
