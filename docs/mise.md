---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-25
summary: How this repo is mise's config directory, how a machine picks its files, and the mise behaviour and rejected options that are easy to get wrong.
created: 2026-11-24T20:30
---

# How this repo uses mise

mise does everything here: tools, packages, dotfiles, services, settings and tasks. This page is the mechanics; what each machine holds is on its own page, listed in the [README](../README.md#layout).

## The repo is mise's config directory

`~/.config/mise` is a symlink to `~/.dotfiles`, so mise reads every file under its native name and every relative path resolves inside the repo. The link is the first `[dotfiles]` entry in `config.toml`. Its source is the absolute `~/.dotfiles`: a relative one would resolve through the link to itself.

## One bootstrap, two steps

Every machine runs the same two steps; only who runs them differs.

```mermaid
flowchart LR
  I["install.sh (the Mac, CachyOS)"] --> C
  H["home-ops (neko, code-server)"] --> C
  P["home-ops (Paseo)"] --> C2
  C["1. mise -E env bootstrap --from url?ref=pin --update<br/>--from-dir ~/.dotfiles --config-dir . --save-env --only final-hook"] --> A["2. mise run apply"]
  C2["1. the same, without --only"]
```

1. **The checkout.** `mise bootstrap --from` clones the repo to `~/.dotfiles` or reuses the clone there, links `~/.config/mise` to it (`--config-dir .`) and saves the declared environment (`--save-env`). `--only final-hook` keeps it from applying anything else. A pin is `?ref=<commit>` with `--update`: mise checks the commit out, forward or back, and stops on a local change that would be overwritten. With neither, an existing clone stays as it is, branch and local work included. mise reuses a clone only when its origin is exactly the `--from` URL, so `install.sh` passes the clone's own.
2. **The apply.** `mise run apply` (module `person`, `scripts/apply`) is the one bootstrap with secrets: the Proton Pass preflight, then `fnox --if-missing error exec -- mise bootstrap`. A person without a session stops there. A pod passes `--unattended`: without a session it still applies what needs no secret (`fresh` on a new volume, `protect`, without dotfiles, once secrets are on disk) and reports it. Every run leaves `~/.local/state/dotfiles.status`, `RESULT MODE DATE COMMIT`, and writes `running` there before it provisions, so a stopped apply never leaves the last start's result; on the pods doctor `pod-start` reads it. `mise run` installs the machine's tools before the task starts, fnox and pass-cli included. On a pod that install must not write the lockfiles either, or the next start's checkout stops on them: home-ops runs both steps with `MISE_LOCKED=1`.

The Paseo pods hold no secrets, so their step 1 applies everything and there is no step 2. neko's step 2 runs from its supervisord in the app container, because apt, `/etc` and `xset` need that container.

After the first run the link exists, and `mise run apply`, `diff`, `sync` and `upgrade` work through it. The `[dotfiles]` entry keeps it like any dotfile (`mise dot status` shows drift; a real directory in the way needs `--force-dotfiles`). Never set `MISE_CONFIG_DIR=~/.dotfiles` on a pod ([paseo](roles/agent-pod.md)).

## How a machine picks its files

Roles and modules, as in mise's [environments](https://mise.jdx.dev/configuration/environments.html) (`[env_sets]`) and [bootstrap modules](https://mise.jdx.dev/bootstrap/modules.html):

```mermaid
flowchart LR
  D["step 1: install.sh or home-ops"] -->|bootstrap --save-env| L["miserc.local.toml<br/>env = [role] (+ extra modules)"]
  M["miserc.toml [env_sets]"] -->|expands the role| E["role, then its modules"]
  L --> E
  B[config.toml] --> R[loaded config]
  E --> F1["config.&lt;role&gt;.toml"]
  E --> F2["conf.d/&lt;module&gt;/mise.&lt;module&gt;.toml"]
  F1 --> R
  F2 --> R
  X[config.local.toml] --> R
```

The machine's role is declared, never detected. The caller names it and mise's own `bootstrap --save-env` writes the untracked `miserc.local.toml`, before it applies anything, so a failed run still leaves the declaration:

- `install.sh` from `DOTFILES_ENV` (the Mac, CachyOS): required on the first run, kept after.
- home-ops from each pod's `DOTFILES_ENV` (neko, code-server, `agent-pod,paseo-overlay`).

A declaration is the machine's set from `miserc.toml`'s `[env_sets]`, which expands it into its role and the modules that role takes, then any modules for that machine only (`paseo-overlay`). mise saves any name, so `install.sh` checks that the first one is a set, and it unsets an inherited `MISE_ENV` so an activated shell's never wins. CI declares each matrix job the same way, and `mise -E desktop-pod` selects a machine for one command. A machine that declares nothing gets `config.toml` alone, and doctor `wiring` fails; the templates read vars with empty defaults, so they still render.

| File | Loads |
| --- | --- |
| `config.toml` | always: the base, what every machine wants, the paseo pods included |
| `config.<role>.toml` | that role: only what its machine has and no module holds |
| `conf.d/<module>/mise.<module>.toml` | that module, when a set (or the declaration) lists it |
| `conf.d/<module>/mise.<module>-<role>.toml` | a combination: what the module needs for one role (`agents-agent-pod`, `zen-desktop-pod`), listed right after the module |
| `config.local.toml` | always, last: untracked per-machine `[vars]` |
| `miserc.toml` | early init: each role's set (`[env_sets]`), `auto_env = false` |
| `miserc.local.toml` | early init, untracked: the declared role |

- **No platform environments.** `auto_env = false`, so `mise.macos.toml` loads only when a set lists the `macos` module, never because the machine is a Mac. A platform file inside a folder would load whatever the selection and escape that folder's `unapply`, and platform envs are left out of `mise_env`, so neither a template nor a profile variant could see them. Explicit, so mise 2027.6.0's new default changes nothing.
- **OS and role differences live inside a module.** By OS: `os =` on a tool, package or `[bootstrap.files]` entry, `os()` in a template, a CPU check in a hook body (Rosetta). By role: `env = "<role>"` on a package, a dotfile's `variants = [{ profile = "<role>" }]` (the roles' fish snippets). A tool, a `[bootstrap.files]` entry, a hook and a doctor check take no such selector (`env` on a tool is not one), so what only one role needs of them is a combination env.
- **An app is one module on every role that runs it** (`zen`, `vscode`, `obsidian`, `anki`, `ghostty`): `mise.<app>.toml` holds the Mac's cask and CachyOS's package, `mise.<app>-desktop-pod.toml` the tool, libraries and `.desktop` file in neko's home volume. No role and no other module names an app's package (`test_an_app_is_one_module_on_every_role`).
- **Templates read vars and name no machine.** A value that depends on the role is a var with an empty default in `config.toml`, set by the role or module that owns it. Git's credential settings (`git_github_helper`, `git_credential_helper`, `git_safe_directory`) come from `config.agent-pod.toml` or `config.editor-pod.toml`. A role's or a module's value beats the base's; a module's beats its role's, so the two never set the same var.
- **mise has no dependencies between modules**, so the few that exist are `REQUIRES` in `tests/test_setup.py` (`bash` needs `starship`), and a set that lists `agents` lists exactly one of its combinations (`test_modules_bring_what_they_need`).
- A role and a module never share a name, a set starts with its role, and no two envs of a set set the same key, except a combination over its own module: their order cannot change the result. Hooks, login items and glob dotfile targets from different folders add up (`test_no_two_envs_of_a_set_set_the_same_key`, `test_roles_and_modules_are_the_only_kinds`).
- A role never names a module's task or file. A module's setup is its own `[bootstrap.hooks.final]`, run after the role's `bootstrap` task. The hook runs its commands itself. Only when it needs a task, it calls `mise -E {{ mise_env | join(sep=",") }} run --skip-tools <module>:<task>`, because the hook's mise does not inherit the run's environment, and because `mise run` would otherwise install every tool of the role first. The final hooks also run in a desktop pod's `fetch` init container (`--only final-hook`, 256 MiB): on a fresh volume, that install was OOM-killed.
- A role's file holds no source files: what has files is a module. A role's own packages, env, vars and tasks stay in `config.<role>.toml`.
- A `conf.d/` folder reads only `mise.toml`, `mise.local.toml`, `mise.<env>.toml` and `mise.<env>.local.toml`, one level deep; here, only `mise.<env>.toml`. Relative sources resolve inside the folder and its tasks run there.
- A module keeps its dotfiles in `home/`, mirroring their target path, declared as one `[dotfile_groups.<module>]` with `root = "<module>/home"` (roots resolve under `settings.dotfiles.root`, the absolute `~/.dotfiles/conf.d`). A whole-file entry needs no `source`: it is found under the root at the target's path. Permissions-only entries stay in `[dotfiles]`. Scripts and task files stay at the module root, not under `home/`.
- A file holding a `[dotfile_groups]` entry cannot also hold merge/block/line edits in `[dotfiles]` (they turn whole-file and refuse to overwrite), and `variants` applies to whole-file entries only. A module whose dotfiles are merge edits — or whose whole files belong to a combination, which cannot declare a second group on the same root — therefore keeps them in `[dotfiles]` with the `source` under `home/` (the `kde` module is the example: fragments in `home/.config/kwinrc/Compositing` and friends).
- A group deploys its entire root, including files not listed in `entries`. Keep sources for other roles outside that root: VS Code's Mac settings merge reads `conf.d/vscode/config/settings.json`, not a file in the desktop pod's `vscode/home` group.
- Renaming a module moves its symlink sources: the old links dangle until the next apply re-points them. On the Mac apply right after pulling (`~/.config/fish/config.fish` is one of them); a pod's start does it, except in `protect` mode. Never rename the `apply` task or its `--unattended` flag, or a role: home-ops runs them and declares the role.
- `[bootstrap.repos]` holds public repos only. A failed clone aborts the whole bootstrap, and on a fresh machine the repos step runs before any credential exists: the git config comes in the later dotfiles step. A wiped neko once stopped there on a private repo. Clone private repos by hand once signed in.

## Every machine follows master

On every machine `~/.dotfiles` runs `master` and applies locked; it is a deploy checkout, and the repo is edited in `~/Repositories/dotfiles`. A pod takes `master` at its start (home-ops). A person machine takes it with `mise run sync` (module `person`), which is the same two steps: `mise bootstrap --from …?ref=master --update`, which fast-forwards the checkout and stops on a local change, then `mise run apply` with `MISE_LOCKED=1`, so it never rewrites lockfiles. `mise doctor project` says when a person machine's checkout is behind `master` on GitHub or has a local change (check `checkout`; offline it checks only the local change). On a pod it saves a restart; from the Mac or code-server, `pc-apply` runs it on the PC.

`mise run upgrade` upgrades the system's packages first, then syncs: `mise bootstrap packages upgrade` everywhere but the PC, where `person-pc` makes it `cachy-update`, a full Arch system update.

Tool versions change on `master`, not on a machine. The `bump` workflow (`.github/workflows/bump.yml`) runs one `mise lock --global --bump` with every set loaded, every Monday, on demand, and when h-wb/skills changes `main`, and keeps one pull request, `bot/bump-locks`, up to date. It merges itself once the checks pass and Kritika approves; each machine then installs those versions at its next locked apply. Each lockfile keeps its own platforms, and releases younger than `minimum_release_age` stay held back, except our own skills (`minimum_release_age_excludes`). `mise run bump` runs the same command by hand; it writes into mise's config directory, which is `~/.dotfiles` on a person machine, so commit from there and put the checkout back on `master` afterwards.

## Remove a module

Every module is its own environment, so mise removes it alone. `mise bootstrap unapply` plans from the config with and without the named environments, so the module's folder must still be on disk:

1. Take the module out of its set in `miserc.toml`, and merge that.
2. On the machine, with the folder still there: `fnox --if-missing error exec -- mise bootstrap unapply <module> --dry-run`, then without `--dry-run`. Name its combinations too (`unapply anki anki-desktop-pod`). unapply renders the whole config, so it needs the same secrets as an apply: without them it stops on the first secret-gated file (the resolver, for one).
3. Clean up what unapply leaves, which its output lists (next paragraph). Packages: `mise bootstrap packages prune`, after a `--dry-run`, since it is not limited to one module. Tools stay installed until the next bootstrap's prune.
4. Delete the folder and its lockfile in a later commit, once every machine that had the module has run step 2.

unapply removes the module's `[dotfiles]` entries and edits, `[bootstrap.files]`, `[bootstrap.directories]`, user services and systemd user units. It keeps what the role or another module still declares, hand-edited targets (reported; `--force` removes them) and non-empty directories. It never touches packages, `[bootstrap.repos]` checkouts, Compose projects, macOS defaults, LaunchAgents, accounts, system services or the firewall. A module's LaunchAgent (`pass-cli-ssh-agent`, `miroir-collector`) stays loaded: unload it with `launchctl bootout` and delete its plist from `~/Library/LaunchAgents`, after checking with `--dry-run` on the Mac that unapply really left it.

On a pod, step 2 cleans the volume; what the module wrote under `/etc` is image state, gone at the next roll anyway. A file dropped from a module or role that stays is not this: give it a `mode = "absent"` entry.

## The minimum version

`min_version = { hard = "2026.12.3" }` in `config.toml` requires the first release that reads the `agents` module's `[skills]` table and its lockfiles, format 6. An older mise fails on them with a parse error (`unknown field … skills`, `unsupported lockfile version 6`), not the clear version message; the PC hit that on 2026.12.2. 2026.11.16 was the first release that provisions Ruby for third-party casks such as Switch on a fresh Mac. The repo also relies on `[env_sets]`, introduced in 2026.11.1. Every pod runs mise from the `ghcr.io/jdx/mise` image, so its tag (Renovate) must stay at or above the minimum. Run `mise self-update` if mise refuses to load the config because its version is too old; a release younger than a day may need its version named (`mise self-update 2026.12.3`). Wait at least a day after a release before making it the minimum, since self-update and mise-action both wait a day.

## Checks

- `mise doctor project` runs the `[doctor.checks.*]`: `wiring`, `config-keys`, `file-modes`, `lockfiles`, `tasks`, `credential-perms`, plus each module's own. The `description`, `run` and `hint` fields are Tera templates, so use `{% raw %}` for a literal `{{`. A check runs after all checks listed in its `depends` field pass. Add a check whenever a regression was caught by hand.
- `mise config explain --file <f>` names every key and flags unknown and deprecated ones. mise only warns on an unknown key, so a typo is a silent no-op; doctor `config-keys` runs it over every committed config.
- `mise tasks info <task>` renders a task without running it. CI does it for every task, hidden ones included.

## Lockfiles

mise writes one lockfile per config file, all in the repo: `mise.lock` (`config.toml`), then one per env, role or module that declares tools, such as `mise.macos.lock` for the macOS module. The `agents` module's `mise.agents.lock` and `mise.agents-agent-pod.lock` also hold its declared skills. Those two use version 6, which requires mise 2026.12.3. New lockfiles such as `mise.macos.lock` get version 5, and older tool lockfiles use version 3.

- Each lockfile lists only the platforms its env runs on: `xremap`, `gaming` linux-x64; the `-desktop-pod` combinations and `editor-pod` linux-x64 and arm64; `person` and `starship` macos-arm64 and both Linux; `mise.lock` keeps them all. A plain `mise lock --global` keeps each file's set. `--platform` applies to every loaded lockfile, so it adds entries where they do not belong (locking an AppImage-only tool for arm64 once picked a different artifact): check `git diff mise*.lock` after any lock.
- A new env's lockfile gets mise's common platform set. When tools move to a new env, move their entries into its lockfile by hand first, so `mise lock --global` keeps their platforms, then check it changes nothing.
- Dependency sidecars live in `locks/`. Commit the paths `mise lock --global --sidecars` prints, with the lockfiles.
- Doctor `lockfiles` is `mise install --locked --dry-run` for the active platform. A locked PyPI graph needs its Python installed even for that, so CI installs Python and uv first.
- `http:` tools are pinned by hand: their URLs read `{{ version }}`, so bump the version, then lock.
- `latest` tools move on `mise run bump`, where you commit: commit the lockfiles it changes. No machine moves them itself.
- Every bootstrap that installs tools ends that phase with the hidden `prune` task (`config.toml`'s `post-tools` hook): `mise prune --yes`, then `uv cache prune`. Each move installs a new version beside the old ones, and unpruned they once filled a Paseo pod's 50Gi home, so its bootstrap could not extract the new ones. Versions a tracked config pins stay. A full disk fails the tools phase before that hook, so a `pre-tools` hook runs `mise prune --yes` first; it needs only mise, while uv may not be installed yet. A `final` hook would not do: `install.sh` and the editor and desktop pods run `--only final-hook` before any tool is installed.

## Behaviour worth knowing

Each of these was checked against mise and has bitten this repo once.

- Task fields (`dir`, `run`, `env`) are Tera templates, comments included: a malformed `{{ }}` in a `#` comment fails the task.
- Templated: task fields, dotfile content (`mode = "template"`), `[bootstrap.files]` content with `template = true`, launchd and systemd values, hook commands, `[shell_alias]`, doctor fields. Literal: every key (so a `[bootstrap.files]` path cannot come from a secret), dotfile `source`, package specs, macOS defaults.
- Inline task and hook bodies run under `sh -o errexit`: an assignment from a failing command substitution ends the body there. End it with `|| true` when empty is an answer.
- A role's `[tasks.bootstrap]`, run last by `mise bootstrap` before the modules' `final` hooks, is a sequential `run = [{ task = "..." }]` list of small tasks with `skip_if` guards; internal ones are `hide = true`. Bodies longer than a few lines are scripts in the module's `tasks/` (`run = "sh tasks/x.sh"`, committed non-executable). `bin/` holds only what goes in `~/.local/bin`.
- Task arguments need a `usage` spec: without one, `mise run t foo` appends `foo` to the last line of a multi-line script. With one, it is `{{ usage.x }}` (`--dry-run` is `usage.dry_run`). A nested `mise run` keeps the terminal, so `diff` calling `apply --dry-run` still lets `pass-cli login` prompt.
- Same-named hooks accumulate across configs; same-named tasks override.
- `{{ config_root }}` in a folder fragment is the folder, doctor checks included. Task templates are the exception: they render in the extending task's project, hence `mise_config_dir` in `proton-pass`.
- Hooks fire on a full `mise bootstrap` and with `--only <step>`, not for sub-commands like `mise bootstrap macos defaults apply`.
- A hook that writes a file the dotfiles step renders is overwritten by it. What must stick goes in the source template.
- `[dotfiles]` never uses sudo. `[bootstrap.files]` is the only way to write a root-owned path; keys are absolute, and it takes `os =` but no `variants`.
- `permissions = "0600"` sets and repairs a target's mode (git records only the executable bit). It works on template, copy and content entries, not symlinks; an entry with only `permissions` never creates the path.
- `mode = "absent"` removes a target a refactor orphaned. Drop the entry once every machine has applied it.
- A var that reads another var is resolved in the file that defines it: overriding `x` higher up does not move `y = "{{ vars.x }}"`. Build a derived string where it is used.
- `[vars]` cannot hold nested tables; `[vars.x]` is only the var's own definition (`default`, `prompt`, `required`).
- `mise vars x=VALUE` saves a per-machine value in `$MISE_STATE_DIR/vars.toml`. Precedence, highest first: an env var named exactly like the var, any config file that sets it, the saved answer, the `default`. A plain `x = "..."` always beats a saved answer, so a saveable var is the table form with `default`.
- mise's `[env]` does not feed `get_env()`, which reads the real process env. That is why templates read `[vars]` that default to `get_env(...)`. String `[vars]` overrides in an env file work; boolean ones do not.
- `mise env` in a `#!/bin/sh` script needs `--shell bash`: from fish it emits `set -gx`, on which dash exits.
- A `merge = true` edit deep-merges tables but replaces arrays whole.
- For `format = "ini"` the subpath is the section with spaces removed from its id (`~/.config/mimeapps.list/DefaultApplications` merges into `[Default Applications]`) and the source carries the full section header, KDE nested groups (`[AC][Display]`) included. One entry per target+section: a second entry on the same pair overrides it, it does not stack. Never merge a whole file (no subpath) or a multi-segment subpath — both misfire.
- `[wrappers.<bin>]` intercept a binary at PATH level, through its shim and `mise activate`'s wrapper dir, even from a bare launchd environment. `args` are inserted before the caller's, so they end with `--`, `<bin>`. This is how an agent gets fnox secrets everywhere ([agents](../conf.d/agents/README.md#keys)).
- `[shell_alias]` is set by `mise activate` (bash, fish), templated without `vars`, and absent from tasks and `mise exec`.
- Bare `mise bootstrap` applies. Use `--dry-run` to look; a dry run does not render dotfile templates.

## Test a change without touching the machine

- Build a sandbox `HOME` whose `.config/mise` links to a copy or worktree, and run from a directory inside it. From `~/.dotfiles`, mise walks up to the live `~/.config/mise` and loads it on top.
- `[bootstrap.files]` apply for real even in a test: retarget the entry first. CI retargets in place, as runners have passwordless sudo.
- LaunchAgents and login items: `--dry-run` only. launchd's domain is the logged-in user, not `$HOME`, so an apply from a sandbox replaces the real `dev.mise.*` agents.
- Linux without the CachyOS box: a temporary mise in `/tmp` with `MISE_CONFIG_DIR=/tmp/<copy>` on the neko pod. From a Mac, tar with `COPYFILE_DISABLE=1 tar --no-mac-metadata`, or `._*` files ship too.

## Not used, and why

| Option | Why not |
| --- | --- |
| A pull on a timer, or `mise bootstrap pull` | A machine moves only when asked: a pod at its start, a person machine when you run `sync`. Pull mode also runs as root, applies only commits signed with an allowed SSH key, and has no Proton Pass session. |
| `--adopt` (clone into `~/.config/mise`) | Runs bootstrap without fnox and moves the checkout off `~/.dotfiles`. |
| `mode = "track"`, `mise dot track ~/.config/mise` | A second history over files the git checkout already is, without a rendering step, so rendered secrets would enter it. |
| An env that overrides another as a toggle | `MISE_ENV` order is last-wins, so the order of a list would silently pick the value. Modules never set each other's keys; a per-machine choice is a saved var (`mise vars`) or a combination env. |
| Platform envs (`auto_env = true`) | Their files load on every machine of that OS, whatever its set, escape a module's `unapply`, and are absent from `mise_env`. The OS is an `os =` on an entry instead. |
| A conf.d folder per machine | A machine is a bundle of topics; a module per topic lets a role take or drop one, and `unapply` remove it. |
| `[bootstrap.secrets]` for the shared templates | A missing secret aborts the whole bootstrap, and a fresh neko volume is provisioned without secrets on purpose ([neko](roles/desktop-pod.md)). It is used only where an empty value would break something: the resolver (`k8s-dns`) and the collector's config. |
| `remove_empty = true` on a secret-gated template | A dead session would delete `~/.ssh/config` instead of blanking it. |
| `mode = "fnox"` for kubeconfigs and WireGuard | fnox keeps such files in its global config, and none is kept on purpose: it would load under every agent wrapper. |
| Task caching | Provisioning depends on machine state that file timestamps cannot vouch for. |
| Dotfile groups as role selectors | They group files by directory tree, not config by role; modules already do that. Groups are used only inside a module, for its `home/` tree (see above). |
| `mise bootstrap plan` | Leaves out dotfiles, tools, hooks, repos and defaults, so the full dry run stays. |
| Unprefixed `[bootstrap.packages]` keys | A module names its package manager; the prefix costs nothing. |
| chezmoi | Replaced by mise. Never run `chezmoi apply`. |
