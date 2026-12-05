---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-25
summary: What this repo sets up on each machine, how to bootstrap one, where each part lives, and how secrets reach the files.
topics:
  - "[[Workshop]]"
  - "[[Device collector]]"
created: 2022-02-20T21:04
---

<div align="center">

### ~/.dotfiles&nbsp;

#### \> Managed with *mise*&nbsp;

</div>

## Overview

Dotfiles and full machine setup for six roles (kinds of machine), managed entirely by [mise](https://mise.jdx.dev): packages (Homebrew formulae and casks, Mac App Store, pacman, apt), macOS defaults and login items, LaunchAgents, systemd units, the firewall, tools and dotfiles. It also defines what every coding agent gets: its tool and memory servers, rendered per scope, and the skills it takes from [h-wb/skills](https://github.com/h-wb/skills). Secrets are injected by [fnox](https://github.com/jdx/fnox), from the cluster's Secrets when the cluster holds them and from Proton Pass otherwise; none is committed.

How this fits with the other repos is in the [handbook](https://github.com/h-wb/handbook): [dotfiles](https://github.com/h-wb/handbook/blob/main/Repos/dotfiles.md), and [Workshop](https://github.com/h-wb/handbook/blob/main/Systems/Workshop.md) for agents.

Two kinds of file, the pattern of mise's [environments](https://mise.jdx.dev/configuration/environments.html) and [bootstrap modules](https://mise.jdx.dev/bootstrap/modules.html): a **role** is a kind of machine, `config.<role>.toml` at the root; a **module** is one block of setup with its files, `conf.d/<module>/`. A role's set in `miserc.toml` lists the modules it takes, and nothing loads by platform (`auto_env = false`).

| Role | Machine | Declared by | Modules | Page |
| --- | --- | --- | --- | --- |
| `mac` | a Mac (this one the MacBook) | `DOTFILES_ENV=mac install.sh`, once | the shared ones, `person`, `macos`, `fish`, `starship`, `wireguard`, `k8s-dns`, `miroir-collector`, `pc-access`; apps `zen`, `vscode`, `obsidian`, `anki`, `ghostty` | [mac](docs/roles/mac.md) |
| `work` | a work Mac | `DOTFILES_ENV=work install.sh`, once | the shared ones, `person`, `macos`, `fish`, `starship`; apps `vscode`, `ghostty`. Nothing personal: no home tunnel, cluster DNS, collector or PC access | [mac](docs/roles/mac.md#work) |
| `desktop-pod` | a KDE Plasma desktop in a pod ([neko](https://github.com/m1k1o/neko)) | home-ops (`components/dotfiles`) | the shared ones, plus `person` with `person-pod`, `fish`, `starship`, `kde` with `kde-desktop-pod`; apps `zen`, `vscode`, `obsidian`, `anki`, each with its `-desktop-pod` combination | [neko](docs/roles/desktop-pod.md) |
| `pc` | a CachyOS KDE gaming desktop | `DOTFILES_ENV=pc install.sh`, once | the shared ones, `person` with `person-pc`, `fish`, `starship`, `kde`, `xremap`, `gaming`, `sshd`, `wake-on-lan`; apps `zen`, `ghostty` | [cachyos](docs/roles/pc.md) |
| `agent-pod` | the headless coding-agent pods | home-ops, `mise -E agent-pod,paseo-overlay bootstrap` | the shared ones, `agents-agent-pod`, `bash`, `starship`; `paseo-overlay` declared after the set | [paseo](docs/roles/agent-pod.md) |
| `editor-pod` | the owner's browser editor in a pod | home-ops (`components/dotfiles`) | the shared ones, `person` with `person-pod`, `fish`, `starship`, `code-server`, `pc-access` | [code-server](docs/roles/editor-pod.md) |

The shared modules, in every set: `git`, `ssh`, `proton-pass` and `agents`. A module several roles take holds what they share, not a copy in each:

| Module | Holds |
| --- | --- |
| `git` | the shared Git config; each role that signs in to GitHub sets its credential helper |
| `person` | what assumes a person and a Proton Pass session: the cluster and credentialed CLIs (kubectl, k9s, aws, bws, metabase), the `apply`, `diff`, `sync`, `upgrade`, `bump` and `land` tasks, the kubeconfig |
| `person-pod` | `person` on a machine in a pod (neko, code-server): pass-cli's key on the volume, doctor `pod-start`. The agent pods take neither |
| `fish` | the shell of every person machine: one `config.fish`, mise's completions and `ef`; not the fish binary, which each role installs. A role's own lines are its `conf.d/<role>.fish` in the module's `home/`, linked only for that role |
| `starship` | the prompt: one config for fish and bash |
| `agents` + `agents-person` / `agents-agent-pod` | the agents' servers and core skills; the combination env adds a role's URLs and keys |
| `zen`, `vscode`, `obsidian`, `anki`, `ghostty` | one module per app, whatever the role: the Mac's cask (`os = "macos"`), CachyOS's package (`env = "pc"`), and the install in neko's home volume as the `<app>-desktop-pod` combination |

Nothing is detected: the caller declares the role, and `mise bootstrap --save-env` writes it to the untracked `miserc.local.toml` (`env = ["desktop-pod"]`). `[env_sets]` in `miserc.toml` adds its modules. With nothing declared, only `config.toml` loads, and doctor `wiring` fails. How that works: [docs/mise.md](docs/mise.md#how-a-machine-picks-its-files).

## Layout

This repo is mise's config directory: `~/.config/mise` is a symlink to `~/.dotfiles`, so mise reads every file here under its native name.

```
config.toml              the base, every machine: tools, env, vars, shell aliases, doctor checks
config.<role>.toml       a role: only what that machine has and no module holds
miserc.toml              each role's set of modules ([env_sets]); auto_env = false
conf.d/<module>/         a module: mise.<module>.toml, its files under home/ (a dotfile group), its tasks/
  git/ ssh/ proton-pass/ agents/   every role
  person/ fish/ starship/          shared by several roles
  zen/ vscode/ obsidian/ anki/ ghostty/   apps, one module each on every role that runs them
  macos/ wireguard/ k8s-dns/ miroir-collector/
  kde/ xremap/ gaming/ sshd/ wake-on-lan/
  bash/ paseo-overlay/ code-server/
docs/roles/              one page per role
fnox.toml                Proton Pass references for provisioning (no values); the agents' own, read from the cluster, are in conf.d/agents/
scripts/                 the apply task's body, the Proton Pass preflight, land
tests/                   regressions, run in throwaway homes
docs/                    how this repo uses mise
```

A role and a module never share a name. A module's only env file is `mise.<module>.toml`, plus a combination `mise.<module>-<role>.toml` where a role needs it changed (`agents-agent-pod`, `zen-desktop-pod`), listed right after the module. OS differences stay inside a module (`os =` on an entry, `os()` in a template), role differences too (`env = "<role>"` on a package, a dotfile's `variants = [{ profile = "<role>" }]`); what no entry can select, tools and files, goes in the combination. Templates read vars and name no machine: the role or module that owns a value sets it (git's credential helper). Every module is its own environment, so `mise bootstrap unapply <module>` removes it alone ([docs/mise.md](docs/mise.md#remove-a-module)).

## Set up a machine

```sh
sh -c "$(curl -fsLs https://raw.githubusercontent.com/h-wb/dotfiles/refs/heads/master/install.sh)"
```

Run it with `DOTFILES_ENV=mac` (the MacBook) or `DOTFILES_ENV=pc` the first time; `mise bootstrap --save-env` keeps it in `miserc.local.toml`, so later runs need it only to change it. On a Mac, sign in to iCloud and the App Store first. The installer installs mise where it is missing, then runs the two steps every machine runs ([docs/mise.md](docs/mise.md#one-bootstrap-two-steps)): `mise bootstrap --from` clones to `~/.dotfiles` (an existing checkout is used as it is: `mise run sync` updates it) and saves the environment, then `mise run apply` provisions with secrets.

The pods run the same two steps from home-ops at every start, at the ref home-ops sets (`DOTFILES_REF`: `master`, so a merge here reaches each pod at its next start) and with the pod's declared environment; their pages say how. A pod's `~/.dotfiles` is checked out again at every start, so edit this repo in `~/Repositories/dotfiles` there.

## Everyday use

```sh
mise run diff           # preview what apply would change (dotfile templates are not rendered)
mise run apply          # provision everything, with secrets
mise run sync           # take the latest master: fast-forward ~/.dotfiles, then apply it locked
mise run upgrade        # upgrade the system's packages, then sync
mise run bump           # where you commit: move the locked tools to their newest versions
mise doctor project     # wiring, config keys, locked-install preview, tasks, file modes
mise run land <pr>      # apply a workflow patch the bot posted on a pull request, and push it as yourself
```

Aliases (`g`, `repo`, `dfa`, ...) are `[shell_alias]` in the configs, set by `mise activate` in fish and bash alike.

## Secrets

Templates read `{{ vars.x }}` and never name a source. Each var defaults to the process environment, so a value can come from:

| Source | Used by |
| --- | --- |
| `fnox exec` injecting Proton Pass secrets (`fnox.toml`) | every person machine (`mise run apply`) |
| an untracked `config.local.toml` `[vars]` (highest precedence) | a machine that prefers a literal |
| a real env var (the pod's `envFrom`) | the neko container, the pods |

A var with no source renders empty and the templates skip their block, so a partial set still produces valid files. That is also the trap: a dead Proton Pass session would render every secret empty over the good copies, so `apply` checks the session first (`scripts/pass-preflight`) and fnox runs with `--if-missing error`.

Two files are the exception, because an empty value would break them: the resolver (`k8s-dns`) and the collector's config (`miroir-collector`) read their values as bootstrap secrets, which abort the run before anything is written. Proton Pass sessions, vaults and grants: [proton-pass](conf.d/proton-pass/README.md).

The kubeconfig is `~/.kube/main.yaml`, from a field on one Proton Pass item, and `KUBECONFIG` lists only it. The edge cluster is reached with `talosctl`, not kubectl. `~/.kube/config` is deliberately unmanaged and left out, so a stale hand-written file cannot win a context-name collision.

## Validate changes

```sh
python3 tests/test_setup.py -v  # Python 3.11+; isolated homes, nothing here is provisioned
mise doctor project
```

CI runs the same tests on macOS and Linux with the minimum and the latest mise, then loads and renders each of the six roles. Its jobs are required checks on `master` (ruleset `required-checks`), and every pod takes `master` at its next start. Commit dependency sidecars (`locks/`) along with `mise*.lock`; `mise lock --global --sidecars` lists them.

## Pages

- [AGENTS.md](AGENTS.md): instructions for agents working on this repo.
- [docs/mise.md](docs/mise.md): how this repo uses mise, what is easy to get wrong, and what was rejected.
- [conf.d/agents](conf.d/agents/README.md): the agents' servers, scopes, keys and skills.
- [conf.d/proton-pass](conf.d/proton-pass/README.md): managed Proton Pass sessions and the vault layout.
- One page per role, in [docs/roles](docs/roles/), linked in the table above.

## Inspiration

- https://github.com/onedr0p/dotfiles
- https://github.com/jdx/dotfiles
