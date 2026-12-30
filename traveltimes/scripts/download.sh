#!/usr/bin/env sh

set -eu

# Check if a parameter has been passed
if [ "$#" -ne 1 ] || [ -z "$1" ]; then
  echo "Usage: $0 <region>"
  exit 1
fi

FILE="${1}-latest.osm.pbf"
URL="https://download.geofabrik.de/europe/spain/${FILE}"
TMP_FILE="/data/${FILE}.download"

trap 'rm -f "$TMP_FILE"' EXIT

# Geofabrik redirects to a file with the date in its name, so the output name
# must be explicit for osrm-prepare to find the new file
echo "Downloading ${URL}..."
MD5=$(curl -fsSL --retry 3 "${URL}.md5")
MD5=${MD5%% *}
curl -fsSL --retry 3 --remote-time -o "$TMP_FILE" \
  -w 'Downloaded %{url_effective} (%{size_download} bytes)\n' "$URL"

# Replace the previous file only if the new one is complete
if ! echo "${MD5}  ${TMP_FILE}" | md5sum -c - >/dev/null; then
  echo "Checksum of ${URL} does not match, try again"
  exit 1
fi
mv "$TMP_FILE" "/data/${FILE}"
echo "Saved /data/${FILE}, md5 ${MD5}"
