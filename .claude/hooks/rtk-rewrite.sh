#!/bin/sh
# Claude Code's Bash PreToolUse hook. rtk only treats its Claude hook as installed when
# settings.json runs `rtk hook claude` or a script with this file name, and otherwise prints
# "No hook installed" into tool output. This shim keeps that name and runs the wrapper that
# skips rg/grep searches rtk would break. Do not let `rtk init -g` overwrite it.
exec node --experimental-strip-types "$(dirname -- "$0")/rtk-safe-rewrite.ts"
