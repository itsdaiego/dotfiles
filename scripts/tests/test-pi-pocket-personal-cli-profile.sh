#!/bin/sh

set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
skill="$repo_dir/.pi/agent/skills/pi-cli/SKILL.md"
runner="$repo_dir/.pi/agent/skills/pi-cli/scripts/run-isolated-pi.sh"
test_home=$(mktemp -d "${TMPDIR:-/tmp}/pi-pocket-profile-test.XXXXXX")
stub="$test_home/pi-stub"
trap 'rm -f "$test_home"/profile "$stub"; rmdir "$test_home"' EXIT HUP INT TERM

grep -F 'The guarded runner inherits the current Pi process environment.' "$skill" >/dev/null
grep -F 'PI_CODING_AGENT_DIR="$HOME/.pi/pi-personal"' "$skill" >/dev/null
grep -F 'PI_CODING_AGENT_DIR="$HOME/.pi/agent"' "$skill" >/dev/null
grep -F 'PI_CODING_AGENT_SESSION_DIR="$HOME/.pi/agent/sessions"' "$skill" >/dev/null
grep -F 'Confirm the runner receives the intended profile' "$skill" >/dev/null

cat >"$stub" <<'STUB'
#!/bin/sh
printf '%s\n' "$PI_CODING_AGENT_DIR" >"$PROFILE_CAPTURE"
exit 0
STUB
chmod +x "$stub"

for profile in "$HOME/.pi/pi-personal" "$HOME/.pi/agent"; do
  PROFILE_CAPTURE="$test_home/profile" \
  PI_CLI_BIN="$stub" \
  PI_CLI_MONITOR_INTERVAL=0.01 \
  PI_CLI_GLOBAL_PROCESS_COUNT_OVERRIDE=0 \
  PI_CLI_TREE_PROCESS_COUNT_OVERRIDE=1 \
  PI_CODING_AGENT_DIR="$profile" \
    "$runner" "profile propagation test" >/dev/null
  grep -Fx "$profile" "$test_home/profile" >/dev/null
done

printf 'Pi CLI Pocket profile selection and propagation checks passed.\n'
