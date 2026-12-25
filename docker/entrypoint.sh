#!/bin/sh
# serve (default), migrate, or server-files. Anything else runs as given.
set -e

case "${1:-serve}" in
  serve)
    python docker/wait_for_db.py
    # exec: the panel's restart button and `docker stop` signal process 1
    exec python main.py
    ;;
  migrate)
    python docker/wait_for_db.py
    exec alembic upgrade head
    ;;
  server-files)
    # the files a server needs next to this image, copied to a mounted /out
    exec cp -r /app/server-files/. /out/
    ;;
  *)
    exec "$@"
    ;;
esac
