#!/bin/bash

# Copyright (c) 2020-2026 CRS4
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

set -o errexit
set -o nounset

CA_NAME="ca"
if type -P ifconfig >/dev/null 2>&1; then
    NETWORK_DATA="$(ifconfig)"
else
    NETWORK_DATA="$(ip -oneline addr)"
fi

# Set Cache FROM and TO from env
CACHE_FROM="${CACHE_FROM:-}"
CACHE_FROM_TYPE="${CACHE_FROM_TYPE:-}"
CACHE_TO="${CACHE_TO:-}"
CACHE_TO_TYPE="${CACHE_TO_TYPE:-}"
if [[ -n "${CACHE_FROM_TYPE}" ]]; then
    CACHE_FROM="--cache-from=type=${CACHE_FROM_TYPE}"
    [[ -n "${CACHE_FROM}" ]] && CACHE_FROM+=",src=${CACHE_FROM}"
fi
if [[ -n "${CACHE_TO_TYPE}" ]]; then
    CACHE_TO="--cache-to=type=${CACHE_TO_TYPE}"
    [[ -n "${CACHE_TO}" ]] && CACHE_TO+=",dest=${CACHE_TO}"
fi

# check if docker buildx is available
if ! docker buildx version >/dev/null 2>&1; then
    echo "Docker buildx is not available. Please install it." >&2
    exit 1
fi

# check if GNU sed is available
gsed=sed
if uname -a | grep -q Darwin; then
    if ! type -P gsed >/dev/null 2>&1; then
        echo "GNU sed is not available. Please install it with 'brew install gnu-sed'" >&2
        exit 1
    else
        gsed=gsed
    fi
fi

IPADDRESSES="$(echo "${NETWORK_DATA}" | "${gsed}" -En 's/127.0.0.1//;s/.*inet (addr:)?(([0-9]*\.){3}[0-9]*).*/\2/p;' | "${gsed}" -e ':a;N;$!ba;s/\n/,/g')"
DOMAINS="lm,lm.local,lifemonitor,lifemonitor.local,lmtests,seek,nginx,wfhub,$(hostname),localhost"

# Add nip.io wildcard domains for each detected IP address
if [[ -n "${IPADDRESSES}" ]]; then
    IFS=',' read -ra _ips <<< "${IPADDRESSES}"
    for _ip in "${_ips[@]}"; do
        [[ -n "${_ip}" ]] && DOMAINS="${DOMAINS},${_ip}.nip.io,*.${_ip}.nip.io,*.lm.${_ip}.nip.io"
    done
fi
IMAGE_NAME="crs4/minica"

# add extra domains
EXTRA_DOMAINS="${EXTRA_DOMAINS:-}"
if [[ -n "${EXTRA_DOMAINS}" ]]; then
    DOMAINS="${DOMAINS},${EXTRA_DOMAINS}"
fi

# script path
current_path="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"

# gen cmd
cmd="minica -ca-cert \"${CA_NAME}.pem\" -ca-key \"${CA_NAME}.key\" -domains \"${DOMAINS}\" -ip-addresses \"${IPADDRESSES}\""

# generate the image
echo "Running command: docker buildx build \
    ${CACHE_FROM} \
    ${CACHE_TO} \
    --load \
    -f \"${current_path}/Dockerfile\" \
    -t \"${IMAGE_NAME}\" \
    \"${current_path}\"" >&2

docker buildx build \
    ${CACHE_FROM} \
    ${CACHE_TO} \
    --load \
    -f "${current_path}/Dockerfile" \
    -t "${IMAGE_NAME}" \
    "${current_path}"

# generate certs
rm -rf "${current_path}/data"
mkdir -p "${current_path}/data"

echo "Generating certificates: ${cmd}" >&2
docker run --rm \
    --user $(id -u):$(id -g) \
    -v "${current_path}/data:/certs" "${IMAGE_NAME}" \
    /bin/bash -c "${cmd}"
