#!/bin/sh
# serve (default), migrate, or server-files. Anything else runs as given.
set -e

case "${1:-serve}" in
  serve)
    python docker/wait_for_db.py
    # exec: `docker stop` must reach Elora, not this shell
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
