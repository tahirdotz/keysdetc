#!/usr/bin/env bash
# KeySDetc pilot server for the shared company server (172.17.231.72).
#
# Everything lives in the folder this script is in (~/keysdetc). Outside it, the script creates
# exactly one thing: a Docker container named "keysdetc-db". That container:
#   - reuses the postgres:16-alpine image already on the server (--pull never: nothing is downloaded),
#   - joins Docker's existing default network (no new network or IP range),
#   - keeps its data in ./pgdata (on /home, not the nearly full / disk),
#   - is only reachable from this server (127.0.0.1:5440), with capped memory and logs.
# No firewall rule, crontab, system service, or other container is touched.
#
#   ./keysdetc.sh setup         first time: Python environment, database, tables
#   ./keysdetc.sh start         start the server for the office network (port 8450, HTTPS)
#   ./keysdetc.sh start local   start it for this machine only (testing)
#   ./keysdetc.sh stop          stop the server (the database keeps running)
#   ./keysdetc.sh status        is everything up? (also run this after a server reboot)
#   ./keysdetc.sh logs          last 50 lines of the server log
#   ./keysdetc.sh users         the daily check: every person's key counts and last upload
#   ./keysdetc.sh invite P2     one-time code that lets P2 connect one laptop (valid 7 days)
#   ./keysdetc.sh analyze [N]   how well can the typing tell people apart? (read-only; N=50/100/200)
#   ./keysdetc.sh delete P1     delete everything about one person (P1) from the server
#   ./keysdetc.sh backup        save the database to backups/ (private file)
#   ./keysdetc.sh took OWNER IMPOSTOR FROM TO
#                               record an impostor test, e.g.  took P1 P4 11:30 11:50
#   ./keysdetc.sh took-check OWNER IMPOSTOR FROM TO
#                               same, but show what it would do and change nothing
#   ./keysdetc.sh takeovers     list the impostor tests recorded so far
#   ./keysdetc.sh snapshot NAME freeze this experiment for the research paper
#   ./keysdetc.sh remove        delete the database container and ALL pilot data
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

PORT=8450
DB_PORT=5440
DB_CT=keysdetc-db
DB_IMAGE=postgres:16-alpine
PY=python3.11

[ -f .env ] || { echo "missing $HERE/.env"; exit 1; }
set -a; . ./.env; set +a
export TMPDIR="$HERE/tmp"            # keep pip/tmp files off the full / disk
export PIP_CACHE_DIR="$HERE/tmp/pip-cache"
export KEYSDETC_DATABASE_URL="postgresql+psycopg://keysdetc:${POSTGRES_PASSWORD}@127.0.0.1:${DB_PORT}/keysdetc"
export KEYSDETC_TLS_CERT="$HERE/certs/cert.pem" KEYSDETC_TLS_KEY="$HERE/certs/key.pem"

server_pid() { [ -f server.pid ] && kill -0 "$(cat server.pid)" 2>/dev/null && cat server.pid; }

db_up() {
    if docker inspect "$DB_CT" >/dev/null 2>&1; then
        docker start "$DB_CT" >/dev/null
    else
        mkdir -p pgdata
        docker run -d --name "$DB_CT" --label app=keysdetc --pull never \
            --restart unless-stopped --memory 512m --cpus 1 \
            --log-opt max-size=10m --log-opt max-file=2 \
            -e POSTGRES_USER=keysdetc -e POSTGRES_DB=keysdetc -e POSTGRES_PASSWORD \
            -v "$HERE/pgdata:/var/lib/postgresql/data" \
            -p "127.0.0.1:${DB_PORT}:5432" \
            "$DB_IMAGE" >/dev/null
    fi
    for _ in $(seq 60); do
        docker exec "$DB_CT" pg_isready -q -h 127.0.0.1 -U keysdetc -d keysdetc && return 0
        sleep 1
    done
    echo "database did not become ready - see: docker logs $DB_CT"; exit 1
}

case "${1:-status}" in
setup)
    mkdir -p tmp logs
    [ -x venv/bin/python ] || "$PY" -m venv venv
    venv/bin/pip install -q --upgrade pip
    venv/bin/pip install -q "./app[server]"
    db_up
    venv/bin/keysdetc-server migrate
    echo "setup done. Next: ./keysdetc.sh start"
    ;;
start)
    if pid=$(server_pid); then echo "already running (pid $pid)"; exit 0; fi
    host=0.0.0.0; [ "${2:-}" = local ] && host=127.0.0.1
    db_up
    mkdir -p logs
    setsid nohup venv/bin/keysdetc-server serve --host "$host" --port "$PORT" \
        >> logs/server.log 2>&1 < /dev/null &
    echo $! > server.pid
    for _ in $(seq 30); do
        curl -fsk -o /dev/null "https://127.0.0.1:${PORT}/v1/health" && { echo "started on $host:$PORT (pid $(cat server.pid))"; exit 0; }
        sleep 1
    done
    echo "server did not answer - see: ./keysdetc.sh logs"; exit 1
    ;;
stop)
    if pid=$(server_pid); then kill "$pid"; rm -f server.pid; echo "stopped"; else echo "not running"; fi
    ;;
status)
    if pid=$(server_pid); then echo "server:   running (pid $pid)"; else echo "server:   NOT running  -> ./keysdetc.sh start"; fi
    echo "database: $(docker inspect -f '{{.State.Status}}' "$DB_CT" 2>/dev/null || echo missing)"
    echo "health:   $(curl -sk -m 5 "https://127.0.0.1:${PORT}/v1/health" || echo 'no answer')"
    echo "data:     $(docker exec "$DB_CT" du -sh /var/lib/postgresql/data 2>/dev/null | cut -f1) database;  /home free: $(df -h /home | awk 'NR==2{print $4}');  / free: $(df -h / | awk 'NR==2{print $4}')"
    ;;
logs)
    tail -n 50 logs/server.log
    ;;
users)
    curl -fsS --cacert certs/cert.pem -H "X-API-Key: $KEYSDETC_ADMIN_KEY" "https://127.0.0.1:${PORT}/v1/users" \
        | venv/bin/python -c "$(cat <<'PY'
import json, sys
users = json.load(sys.stdin)
if not users:
    print("no one has registered yet")
for u in users:
    e = u["enrollment"]
    seen = (u["last_seen_at"] or "never")[:16].replace("T", " ")
    data = (u["last_data_at"] or "never")[:16].replace("T", " ")
    ready = "YES" if e["ready"] else "no"
    start = (f"started {u['first_data_day']} (today is day {u['days_since_start']}), "
             f"typed on {e['days']} different days" if u["first_data_day"] else "no typing received yet")
    print(f"{u['employee_id']}")
    print(f"   {start}")
    print(f"   keys today {u['keys_today']}, total {u['keys_total']}")
    print(f"   READY: {ready}   (keys {e['keys']} of {e['required']}, days {e['days']} of {e['required_days']})")
    print(f"   last seen {seen}, last data {data}  (UTC; Dhaka = +6h)")
    print(f"   by category: {u['keys_by_category'] or '-'}")
    print()
PY
)"
    ;;
invite)
    id="${2:?usage: ./keysdetc.sh invite P2}"
    [[ "$id" =~ ^[A-Za-z0-9._-]{1,64}$ ]] || { echo "use only letters, digits, dots, dashes and underscores"; exit 1; }
    curl -fsS --cacert certs/cert.pem -H "X-API-Key: $KEYSDETC_ADMIN_KEY" -H "Content-Type: application/json" \
        -d "{\"employee_id\": \"$id\"}" "https://127.0.0.1:${PORT}/v1/enrollment-codes" \
        | venv/bin/python -c "$(cat <<'PY'
import json, sys
c = json.load(sys.stdin)
print(f"One-time code for {c['employee_id']}. It connects one laptop and expires on {c['expires_at'][:10]}.")
print("Put this line in agent.yaml on that laptop, before install.cmd:")
print()
print(f"enrollment_code: \"{c['enrollment_code']}\"")
print()
print(f"In the consent window, the employee ID must be exactly: {c['employee_id']}")
PY
)"
    ;;
analyze)
    n="${2:-200}"
    export KEYSDETC_DATABASE_URL
    echo "=== How much data do we have? (window $n) ==="
    venv/bin/keysdetc-analyze --window "$n" summary
    echo
    echo "=== Can it tell people apart? (window $n) ==="
    venv/bin/keysdetc-analyze --window "$n" baseline
    ;;
delete)
    id="${2:?usage: ./keysdetc.sh delete P1}"
    curl -fsS --cacert certs/cert.pem -H "X-API-Key: $KEYSDETC_ADMIN_KEY" -X DELETE \
        "https://127.0.0.1:${PORT}/v1/users/${id}/data?purge=true"; echo
    ;;
backup)
    mkdir -p backups; chmod 700 backups
    f="backups/keysdetc-$(date +%Y%m%d-%H%M).sql.gz"
    (umask 077; docker exec "$DB_CT" pg_dump -U keysdetc keysdetc | gzip > "$f")
    echo "saved $HERE/$f ($(du -h "$f" | cut -f1))"
    ;;
took|took-check)
    # ./keysdetc.sh took P1 P4 11:30 11:50 ["notes"]
    [ $# -ge 5 ] || { echo "usage: ./keysdetc.sh $1 OWNER IMPOSTOR FROM TO [\"notes\"]"
                      echo "e.g.   ./keysdetc.sh $1 P1 P4 11:30 11:50"
                      echo "       OWNER    = whose laptop it was"
                      echo "       IMPOSTOR = who actually typed"
                      echo "       FROM TO  = when they typed, today, as HH:MM."
                      echo "                  Round outwards: 11:32-11:46 -> 11:30 11:50"
                      exit 1; }
    export KEYSDETC_DATABASE_URL
    dry=""; [ "$1" = took-check ] && dry="--dry-run"
    venv/bin/keysdetc-analyze takeover --owner "$2" --impostor "$3" \
        --start "$4" --end "$5" ${6:+--notes "$6"} $dry
    ;;
takeovers)
    export KEYSDETC_DATABASE_URL
    venv/bin/keysdetc-analyze takeovers
    ;;
snapshot)
    name="${2:?usage: ./keysdetc.sh snapshot NAME   (e.g. phaseA-bag)}"
    out="exports/${name}"
    [ -e "$out" ] && { echo "$HERE/$out already exists. Pick another name."; exit 1; }
    export KEYSDETC_DATABASE_URL
    mkdir -p exports; chmod 700 exports
    venv/bin/keysdetc-analyze snapshot "$name" --out exports
    # the raw dump lives beside the derived files, and is the one to delete first
    (umask 077; docker exec "$DB_CT" pg_dump -U keysdetc keysdetc | gzip > "$out/database.sql.gz")
    chmod -R go-rwx "$out"
    echo
    echo "snapshot folder: $HERE/$out"
    ls -la "$out"
    echo
    echo "Copy it to your Mac with this command, run ON THE MAC:"
    echo "  scp -r hr@172.17.231.72:keysdetc/$out ~/Desktop/"
    ;;
remove)
    read -r -p "Delete the KeySDetc database container and ALL pilot data? type YES: " ok
    [ "$ok" = YES ] || { echo "cancelled"; exit 1; }
    "$0" stop || true
    # pgdata files belong to the container's postgres user, so delete them from inside a container
    docker run --rm --pull never -v "$HERE/pgdata:/d" "$DB_IMAGE" sh -c 'rm -rf /d/* /d/.[!.]* 2>/dev/null; true'
    docker rm -f "$DB_CT" >/dev/null 2>&1 || true
    echo "removed. To delete the program too:  rm -rf $HERE"
    ;;
help|-h|--help)
    sed -n '2,29p' "$0"
    ;;
*)
    echo "unknown command: ${1}"; echo
    sed -n '2,29p' "$0"; exit 1
    ;;
esac
