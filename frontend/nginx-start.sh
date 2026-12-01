#!/bin/sh
# Nginx uses QUIT to drain active requests. Translate the container's TERM.
if [ "$1" != nginx ]; then
  exec "$@"
fi

nginx_pid=
stopping=false
graceful_stop() {
  stopping=true
  if [ -n "$nginx_pid" ]; then
    trap '' TERM INT QUIT
    # Nginx writes its pidfile after installing its signal handlers. Its
    # background process can inherit an ignored QUIT before that point.
    signal=TERM
    if [ -f /tmp/nginx.pid ] && IFS= read -r master_pid < /tmp/nginx.pid && [ "$master_pid" = "$nginx_pid" ]; then
      signal=QUIT
    fi
    kill "-$signal" "$nginx_pid" 2>/dev/null || :
  fi
}
trap graceful_stop TERM INT QUIT
# A previous master may have left this PID in a persistent /tmp.
rm -f /tmp/nginx.pid || exit 1
"$@" &
nginx_pid=$!
if [ "$stopping" = true ]; then
  graceful_stop
fi

wait "$nginx_pid"
status=$?
if [ "$stopping" = true ]; then
  # A trapped signal interrupts wait. A second wait returns the child's
  # status, or 127 if the first wait already consumed it.
  wait "$nginx_pid" 2>/dev/null
  reaped_status=$?
  if [ "$reaped_status" -ne 127 ]; then
    status=$reaped_status
  fi
fi
exit "$status"
