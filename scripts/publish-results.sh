#!/usr/bin/env bash
# Append downloaded result artifacts to the durable data branch and push it.
#   scripts/publish-results.sh <incoming-dir>
# Intended for the trusted publish job; needs push access to `origin`.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
incoming=$(cd "$1" && pwd)
branch=${DATA_BRANCH:-benchmark-data}
tree=$(mktemp -d)/data
scratch="publish-$$" # local name only, so that a failed run leaves nothing behind
cd "$root"
cleanup() {
  git worktree remove --force "$tree" 2>/dev/null || true
  git branch -qD "$scratch" 2>/dev/null || true
}
trap cleanup EXIT

# `--exit-code` returns 2 only when the branch is absent; other failures must abort,
# otherwise a network error would start an empty history.
found=0
git ls-remote --exit-code --heads origin "$branch" >/dev/null || found=$?
case $found in
  0)
    git fetch --depth=1 origin "$branch"
    git worktree add --detach "$tree" FETCH_HEAD
    ;;
  2)
    git worktree add --detach "$tree"
    git -C "$tree" checkout -q --orphan "$scratch"
    git -C "$tree" rm -rfq --cached .
    git -C "$tree" clean -fdxq
    ;;
  *) echo "cannot query origin (exit $found)" >&2; exit 1 ;;
esac

rejected=0
python3 -m runner merge --incoming "$incoming" --data "$tree" || rejected=$?

git -C "$tree" add -A
if git -C "$tree" diff --cached --quiet; then
  echo "nothing to publish"
else
  git -C "$tree" -c user.name="github-actions[bot]" \
    -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit -qm "Add benchmark results ${GITHUB_RUN_ID:-manual}"
  git -C "$tree" push origin "HEAD:refs/heads/$branch"
fi
exit "$rejected"
