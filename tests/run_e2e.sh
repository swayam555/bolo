#!/bin/bash
# The end-to-end tests always run in an invisible GNOME session, never on your screen.
exec "$(dirname "$(readlink -f "$0")")/run_isolated.sh" "$@"
