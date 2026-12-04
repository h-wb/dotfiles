# mise's post-tools hook calls this after the skills are fetched.
set -eu
mise=$1
repo=$2
envs=$3

# Leave the old links usable on workstations that have yet to update mise.
if ! "$mise" skills upgrade --help >/dev/null 2>&1; then
  printf '%s\n' 'Declared skills require mise 2026.12.3 or newer.' >&2
  exit 0
fi

# A fetch can warn and continue even in locked mode. Keep the old links until
# mise has the declared skills available.
status=$("$mise" -C "$HOME" -E "$envs" skills ls --json 2>&1 >/dev/null)
case $status in
  *'from github:h-wb/skills@'*' is not installed:'*)
    printf '%s\n' "$status" >&2
    exit 1 ;;
esac

for dir in .agents/skills .claude/skills; do
  # The old dotfile links are outside mise skills' ownership, even when dangling.
  for link in "$HOME/$dir/"*; do
    [ -L "$link" ] || continue
    case $(readlink "$link") in
      "$repo"/vendor/skills/groups/*|"$repo"/conf.d/agents/../../vendor/skills/groups/*|\
      "$HOME/.dotfiles"/vendor/skills/groups/*|"$HOME/.dotfiles"/conf.d/agents/../../vendor/skills/groups/*)
        rm "$link" ;;
    esac
  done
  MISE_SKILLS_DIR="$dir" "$mise" -E "$envs" skills sync --global --prune
done
