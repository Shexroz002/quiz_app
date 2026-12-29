#!/bin/sh

set -u

log_file=/tunnel/cloudflared.log
tunnel_pid=
tail_pid=

cleanup() {
    [ -z "$tunnel_pid" ] || kill "$tunnel_pid" 2>/dev/null || true
    [ -z "$tail_pid" ] || kill "$tail_pid" 2>/dev/null || true
    exit 0
}

trap cleanup INT TERM

while true; do
    : > "$log_file"
    cloudflared tunnel \
        --no-autoupdate \
        --protocol http2 \
        --url http://host.docker.internal:5174 \
        > "$log_file" 2>&1 &
    tunnel_pid=$!

    tail -n +1 -f "$log_file" &
    tail_pid=$!

    while kill -0 "$tunnel_pid" 2>/dev/null; do
        if grep -q "Unauthorized: Tunnel not found" "$log_file"; then
            kill "$tunnel_pid" 2>/dev/null || true
            break
        fi
        sleep 2
    done

    wait "$tunnel_pid" 2>/dev/null || true
    kill "$tail_pid" 2>/dev/null || true
    wait "$tail_pid" 2>/dev/null || true
    tunnel_pid=
    tail_pid=
    sleep 1
done
