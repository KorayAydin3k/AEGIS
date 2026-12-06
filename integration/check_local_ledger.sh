#!/usr/bin/env bash
# Run from the repository root with pgserver installed in the test environment.
set -euo pipefail
python=.venv/bin/python
bin=$("$python" -c 'import pgserver; from pathlib import Path; print(Path(pgserver.__file__).parent / "pginstall/bin")')
work=$(mktemp -d)
cleanup() {
    if [[ -f "$work/data/postmaster.pid" ]]; then
        "$bin/pg_ctl" -D "$work/data" -m fast -w stop || return
    fi
    rm -rf -- "$work"
}
trap cleanup EXIT
umask 077
password=$("$python" -c 'import secrets; print(secrets.token_hex(24))')
printf '%s\n' "$password" > "$work/password"
"$bin/initdb" -D "$work/data" -U postgres -A scram-sha-256 --pwfile="$work/password" > "$work/init.log"
port=$("$python" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
if ! "$bin/pg_ctl" -D "$work/data" -l "$work/server.log" -o "-p $port -h 127.0.0.1 -c unix_socket_directories=''" -w start; then
    cat "$work/server.log" >&2
    exit 1
fi
export AEGIS_TEST_LEDGER_DSN="postgresql://postgres:$password@127.0.0.1:$port/postgres"
"$python" -m pytest -q integration/test_ledger.py
