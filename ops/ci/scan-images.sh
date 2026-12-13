#!/bin/sh
# Known vulnerabilities in the images we build (addendum 0057), with Grype pinned by digest.
# Fails on fixable findings of severity high or critical; the images in REPORT_ONLY only report.
# The output shows counts per severity, never the findings: details with the same command locally.
set -eu
GRYPE="${GRYPE_IMAGE:-anchore/grype:v0.122.1@sha256:661583704a253c0448ed63998b5ea2cd9d5a76ee71eedc4aed439b8ce3e93a1c}"
IMAGES="${SCAN_IMAGES:-api mocks sandbox mail-bridge caddy}"
REPORT_ONLY="${REPORT_ONLY:-caddy}"
PREFIX="${IMAGE_PREFIX:-business-agent}"
TAG="${IMAGE_TAG:-local}"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
docker volume create grype-db >/dev/null
docker run --rm -v grype-db:/db -e GRYPE_DB_CACHE_DIR=/db "$GRYPE" db update -q
failed=0
for image in $IMAGES; do
  docker save "$PREFIX/$image:$TAG" -o "$work/$image.tar"
  docker run --rm -v "$work:/scan:ro" -v grype-db:/db -e GRYPE_DB_CACHE_DIR=/db \
    -e GRYPE_DB_AUTO_UPDATE=false "$GRYPE" "docker-archive:/scan/$image.tar" --only-fixed -o json -q \
    > "$work/$image.json"
  rm "$work/$image.tar"
  counts=$(jq -r '[.matches[].vulnerability.severity] | group_by(.) | map("\(.[0]) \(length)") | join(", ")' "$work/$image.json")
  blocking=$(jq '[.matches[] | select(.vulnerability.severity == "High" or .vulnerability.severity == "Critical")] | length' "$work/$image.json")
  case " $REPORT_ONLY " in
    *" $image "*) mode="report only" ;;
    *) mode="blocking"; [ "$blocking" -eq 0 ] || failed=1 ;;
  esac
  echo "$image ($mode): fixable findings: ${counts:-none}"
done
exit "$failed"
