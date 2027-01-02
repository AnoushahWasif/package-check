#!/usr/bin/env bash
# What action.yml runs. Compares a pull request's merge commit with the branch it would merge into.
set -uo pipefail

case "$FAIL_ON" in
  "do not install") failing=" 1 " ;;
  "ask a person") failing=" 1 2 " ;;
  "could not check") failing=" 1 2 3 " ;;
  *)
    echo "::error::fail-on must be \"do not install\", \"ask a person\" or \"could not check\""
    exit 64
    ;;
esac

if ! git -C "$GITHUB_WORKSPACE" rev-parse --verify --quiet "HEAD^2" > /dev/null; then
  echo "::error::package-check needs the pull request's merge commit and its parents. Run it on pull_request, after actions/checkout with fetch-depth: 2."
  exit 64
fi

uv run --locked --no-dev --python 3.12 package-check changes --github --no-cache --repo "$GITHUB_WORKSPACE" "HEAD^1"
code=$?
# 64 and 70 mean it didn't finish, which must never pass
if [[ $code -gt 3 || "$failing" == *" $code "* ]]; then
  exit "$code"
fi
