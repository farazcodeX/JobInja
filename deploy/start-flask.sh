#!/bin/sh
set -eu

: "${JOBINJA_API_TOKEN:?Set JOBINJA_API_TOKEN in the deployment secret store.}"
: "${JOBINJA_DATA_DIR:?Set JOBINJA_DATA_DIR to an existing private persistent directory.}"
case "${JOBINJA_DATA_DIR}" in
    /*) ;;
    *) printf '%s\n' 'JOBINJA_DATA_DIR must be an absolute path.' >&2; exit 1 ;;
esac
if [ ! -d "${JOBINJA_DATA_DIR}" ] || [ ! -w "${JOBINJA_DATA_DIR}" ]; then
    printf '%s\n' 'JOBINJA_DATA_DIR must be an existing writable directory.' >&2
    exit 1
fi

umask 077
export FLASK_DEBUG=0
exec python -m gunicorn \
    --no-control-socket \
    --bind "${JOBINJA_BIND_HOST:-127.0.0.1}:${PORT:-8000}" \
    --workers 1 --threads 4 \
    'jobinja.api:create_app()'
