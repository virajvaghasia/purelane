#!/usr/bin/env bash
# One look at our Slurm work: jobs that failed or timed out and were not rerun, jobs that can
# never start (an afterok dependency failed: Slurm leaves them pending forever and tells no one),
# home quota and queue headroom. Exits 1 when something needs a look, so cron can mail it.
#
#   bash infra/slurm/watch.sh                          # on a login node; last 48 hours
#   PL_WATCH_HOURS=12 bash infra/slurm/watch.sh
#   ssh <login-node> 'bash -s' < infra/slurm/watch.sh  # from a laptop, no checkout needed
#
# A failed job counts as rerun when a job with the same name runs, waits, or completed after it
# ended. Chains reuse step names, so a rerun under a new name still shows until it ages out.
set -euo pipefail
hours="${PL_WATCH_HOURS:-48}"
home_alert_gib="${PL_HOME_ALERT_GIB:-95}"
submit_limit="${PL_SUBMIT_LIMIT:-120}"
user="${USER:?}"
attention=0

since=$(date -d "-${hours} hours" +%Y-%m-%dT%H:%M)
jobs=$(sacct -u "$user" -S "$since" -X -n -P -o JobID,JobName,State,Elapsed,End || true)
echo "== failed or timed out in the last ${hours} h, not rerun"
bad=$(awk -F'|' '
  { state = $3; sub(/ .*/, "", state)
    n++; names[n] = $2; states[n] = state; ends[n] = $5; lines[n] = $0 }
  END {
    for (i = 1; i <= n; i++) {
      if (states[i] !~ /^(FAILED|TIMEOUT|OUT_OF_MEMORY|NODE_FAIL|BOOT_FAIL|DEADLINE)$/) continue
      rerun = 0
      for (j = 1; j <= n; j++) {
        if (names[j] != names[i]) continue
        if (states[j] ~ /^(RUNNING|PENDING|REQUEUED)$/) rerun = 1
        if (states[j] == "COMPLETED" && ends[j] > ends[i]) rerun = 1
      }
      if (!rerun) print lines[i]
    }
  }' <<< "$jobs")
if [[ -n "$bad" ]]; then
  attention=1
  column -t -s'|' <<< "$bad"
else
  echo "none"
fi

echo "== pending forever (dependency can never be satisfied)"
never=$(squeue -u "$user" -h -o '%i|%j|%r' | awk -F'|' '$3 == "DependencyNeverSatisfied"')
if [[ -n "$never" ]]; then
  attention=1
  column -t -s'|' <<< "$never"
  echo "fix: scancel them, or rewire with scontrol update jobid=<id> dependency=afterany:<ids>"
else
  echo "none"
fi

echo "== queue"
running=$(squeue -u "$user" -h -r -t RUNNING | wc -l)
queued=$(squeue -u "$user" -h -r | wc -l)
echo "${running} running, ${queued} in the queue (submit limit ${submit_limit})"
if ((queued * 10 >= submit_limit * 9)); then
  attention=1
  echo "within 10% of the submit limit"
fi

echo "== home quota"
quota_tool=$(command -v myquota || echo /apps/utilities/myquota)
if [[ -x "$quota_tool" ]]; then
  used=$("$quota_tool" 2> /dev/null | awk -v d="$HOME" '$1 == d {
    v = $2; if ($3 == "TiB") v *= 1024; else if ($3 == "MiB") v /= 1024; print v }')
  if [[ -n "$used" ]]; then
    echo "${used} GiB used (alert at ${home_alert_gib} GiB)"
    if awk -v u="$used" -v a="$home_alert_gib" 'BEGIN { exit !(u >= a) }'; then
      attention=1
      echo "home is over the alert level"
    fi
  else
    echo "no line for $HOME in myquota"
  fi
else
  echo "myquota not found; skipped"
fi

exit "$attention"
