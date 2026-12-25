#!/usr/bin/env bash
# Nama lama. Pakai ./setup.sh; skrip ini memasang semuanya seperti dulu.
exec "$(dirname "${BASH_SOURCE[0]}")/../setup.sh" --browser --webhook "$@"
