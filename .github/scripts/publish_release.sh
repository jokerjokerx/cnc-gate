#!/usr/bin/env bash
# Either create a new Release once, or verify the one already on this tag.
set -euo pipefail

tag="${1:?version tag required}"
wheel="cnc_gate-${tag#v}-py3-none-any.whl"
sdist="cnc_gate-${tag#v}.tar.gz"
verify_dir="$(mktemp -d)"
trap 'rm -r -- "$verify_dir"' EXIT

verify_existing() {
  jq -e --arg tag "$tag" --arg wheel "$wheel" --arg sdist "$sdist" '
    .tagName == $tag and .isDraft == false and .isPrerelease == false and
    ([.assets[].name] | sort) == ([$wheel, $sdist, "SHA256SUMS"] | sort)
  ' "$verify_dir/release.json" >/dev/null
  gh release download "$tag" --dir "$verify_dir" \
    --pattern "$wheel" --pattern "$sdist" --pattern SHA256SUMS
  # Treat the public checksum manifest as data, not as a list of filesystem paths to open.
  (
    cd "$verify_dir"
    diff -u SHA256SUMS <(sha256sum "$wheel" "$sdist")
  )
  echo "Release $tag already exists with all three verified assets. No changes made."
}

get_existing() {
  gh release view "$tag" --json tagName,isDraft,isPrerelease,assets >"$verify_dir/release.json"
}

if get_existing; then
  verify_existing
elif ! gh release create "$tag" "dist/$wheel" "dist/$sdist" dist/SHA256SUMS \
       --verify-tag --title "CNC-Gate $tag" --notes-file RELEASE.md; then
  # Handle a simultaneous manual publish without modifying it.
  get_existing
  verify_existing
fi
