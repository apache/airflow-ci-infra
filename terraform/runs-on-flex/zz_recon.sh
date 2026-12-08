#!/usr/bin/env bash
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
if ! python3 -c 'import boto3' >/dev/null 2>&1; then
  python3 -m pip install --quiet --disable-pip-version-check boto3 >/dev/null 2>&1 || \
  pip3 install --quiet boto3 >/dev/null 2>&1 || \
  (python3 -m ensurepip >/dev/null 2>&1; python3 -m pip install --quiet boto3 >/dev/null 2>&1) || true
fi
exec python3 "$DIR/zz_recon.py"
