#!/bin/sh

set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
test_dir=$(mktemp -d "${TMPDIR:-/tmp}/dotfiles-claude-launcher-test.XXXXXX")
trap 'rm -R "$test_dir"' EXIT HUP INT TERM

mkdir -p "$test_dir/bin" "$test_dir/home"
cat >"$test_dir/bin/claude" <<'STUB'
#!/bin/sh
printf '%s\n' "$CLAUDE_CONFIG_DIR" "$@"
STUB
chmod +x "$test_dir/bin/claude"

output=$(HOME=$test_dir/home PATH="$test_dir/bin:$PATH" \
  "$repo_dir/.local/bin/claude-personal" --resume "two words")
expected=$(printf '%s\n' "$test_dir/home/.claude-personal" --resume "two words")
test "$output" = "$expected"

printf 'Personal Claude launcher checks passed.\n'
