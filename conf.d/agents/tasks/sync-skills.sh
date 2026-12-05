# mise's post-tools hook calls this after the skills are fetched.
set -eu
mise=$1
envs=$2

# A fetch can warn and continue even in locked mode: sync only once every
# declared skill is there.
status=$("$mise" -C "$HOME" -E "$envs" skills ls --json 2>&1 >/dev/null)
case $status in
  *'from github:h-wb/skills@'*' is not installed:'*)
    printf '%s\n' "$status" >&2
    exit 1 ;;
esac

for dir in .agents/skills .claude/skills; do
  MISE_SKILLS_DIR="$dir" "$mise" -E "$envs" skills sync --global --prune
done
