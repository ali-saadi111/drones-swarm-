#!/usr/bin/env bash
# ./launch.sh scenarios/<name>.yaml [options]   -> tools/launch.sh (see there)
exec "$(dirname "${BASH_SOURCE[0]}")/tools/launch.sh" "$@"
