#!/usr/bin/env bash
# Either create a new Release once, or verify the one already on this tag.
set -euo pipefail

tag="${1:?version tag required}"
# Stable automatic publication only. A release candidate must be explicitly
# published as a pre-release using its independently verified artifacts.
if [[ ! "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Automatic publication is restricted to stable vMAJOR.MINOR.PATCH tags; no release write attempted." >&2
  exit 2
fi
wheel="cnc_gate-${tag#v}-py3-none-any.whl"
sdist="cnc_gate-${tag#v}.tar.gz"
verify_dir="$(mktemp -d)"
trap 'rm -r -- "$verify_dir"' EXIT

verify_existing() {
  jq -e --arg tag "$tag" --arg wheel "$wheel" --arg sdist "$sdist" '
    .tag_name == $tag and .draft == false and .prerelease == false and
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
  local gh_status=0 http_status
  gh api --include "repos/${GITHUB_REPOSITORY:?}/releases/tags/$tag" \
    >"$verify_dir/response" || gh_status=$?
  http_status="$(awk 'NR == 1 && $1 ~ /^HTTP\// {print $2}' "$verify_dir/response")"
  case "$http_status" in
    200)
      [[ "$gh_status" == 0 ]] || return 1
      awk 'body {print; next} /^[[:space:]]*$/ {body=1}' "$verify_dir/response" >"$verify_dir/release.json"
      ;;
    404)
      return 4
      ;;
    *)
      echo "Could not verify release $tag (HTTP ${http_status:-unavailable}). No write attempted." >&2
      return 1
      ;;
  esac
}

status=0
get_existing || status=$?
case "$status" in
  0)
    verify_existing
    ;;
  4)
    if ! gh release create "$tag" "dist/$wheel" "dist/$sdist" dist/SHA256SUMS \
         --verify-tag --title "CNC-Gate $tag" --notes-file RELEASE.md; then
      # Handle a simultaneous manual publish without modifying it.
      get_existing
      verify_existing
    fi
    ;;
  *)
    exit "$status"
    ;;
esac
