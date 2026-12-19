#!/usr/bin/env bash
set -euo pipefail
export GIT_PAGER=cat GH_PAGER=cat
cd "$(dirname "$0")/.."
command -v gh >/dev/null || { echo 'Install GitHub CLI first.'; exit 1; }
gh auth status --hostname github.com || gh auth login --hostname github.com --web --git-protocol https --scopes workflow
gh auth setup-git --hostname github.com
login=$(gh api user --jq .login)
id=$(gh api user --jq .id)
repo="$login/hazardwatch-uk"
if git remote get-url origin >/dev/null 2>&1; then
  [[ $(git remote get-url origin) == "https://github.com/$repo.git" ]] || { echo 'Check existing origin before continuing.'; exit 1; }
fi
if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
  git --no-pager diff --cached --stat
  read -rp "Commit the staged files and publish to private $repo? [y/N] " answer
  [[ $answer == y || $answer == Y ]] || exit 1
  git -c user.name="$login" -c user.email="${id}+${login}@users.noreply.github.com" commit -m 'Build HazardWatch UK Phase 1 pipeline and verification workflow'
fi
if ! git remote get-url origin >/dev/null 2>&1; then
  gh repo create "$repo" --private
  git remote add origin "https://github.com/$repo.git"
fi
[[ $(gh api "repos/$repo" --jq .private) == true ]]
git push -u origin main
echo "https://github.com/$repo/actions"
for attempt in {1..12}; do
  run=$(gh run list --repo "$repo" --commit "$(git rev-parse HEAD)" --limit 1 --json databaseId --jq '.[0].databaseId // empty')
  if [[ -n $run ]]; then
    exec gh run watch "$run" --repo "$repo" --exit-status
  fi
  sleep 5
done
echo 'No workflow run found yet. Check Actions settings.'
exit 1
