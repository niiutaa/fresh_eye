#!/bin/bash
# Shortcut for install.py.
exec python3 -B "$(dirname "$0")/install.py" "$@"
