#!/bin/sh
set -eu
umask 077
here=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
case "${1-}" in
  --uninstall) shift; exec "$here/bdw-install" uninstall "$@" ;;
  install|verify|account|uninstall) exec "$here/bdw-install" "$@" ;;
  --site) exec "$here/bdw-install" install "$@" ;;
  "") exec "$here/bdw-install" install --site "$here/../site.json" ;;
  *) echo "Usage: sh install-offline.sh [--site FILE [--shell ask|skip] | verify --root DIR | --uninstall --root DIR]" >&2; exit 2 ;;
esac
