#!/usr/bin/env bash
# Push one annotated tag, retrying a transient git-service failure.
#
# GitHub's git backend occasionally rejects a tag push with a bare
# "! [remote rejected] vX.Y.Z -> vX.Y.Z (failed)" even though the token and the
# repository rules allow it. That is how v0.4.5 lost its tag after dev and
# latest had already moved. A retry rides out the transient case; a policy
# rejection still fails after the last attempt, and the release is then
# finished with `release.yml -f resume=true -f version=X.Y.Z`.
set -euo pipefail

tag="${1:?usage: push_tag.sh <tag> [attempts]}"
attempts="${2:-4}"

for attempt in $(seq 1 "${attempts}"); do
  if git push origin "${tag}"; then
    exit 0
  fi
  echo "::warning::push of ${tag} failed (attempt ${attempt}/${attempts})"
  sleep $((attempt * 5))
done

echo "::error::could not push tag ${tag} after ${attempts} attempts"
exit 1
