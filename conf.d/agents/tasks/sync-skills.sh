# mise's post-tools hook calls this after the skills are fetched.
set -eu
mise=$1
envs=$2

# A fetch can warn and continue even in locked mode. Keep the old links until
# mise has the declared skills available.
status=$("$mise" -C "$HOME" -E "$envs" skills ls --json 2>&1 >/dev/null)
case $status in
  *'from github:h-wb/skills@'*' is not installed:'*)
    printf '%s\n' "$status" >&2
    exit 1 ;;
esac

for dir in .agents/skills .claude/skills; do
  # Links into the old vendor/skills catalogue are not mise's, so it skips
  # them, dangling, instead of linking the skill. Whatever folder they went
  # through: conf.d/ai and conf.d/paseo before conf.d/agents.
  for link in "$HOME/$dir/"*; do
    [ -L "$link" ] || continue
    case $(readlink "$link") in
      */vendor/skills/groups/*) rm "$link" ;;
    esac
  done
  MISE_SKILLS_DIR="$dir" "$mise" -E "$envs" skills sync --global --prune
done
