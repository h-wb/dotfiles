---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-03
summary: What every Mac and the MacBook get from this repo, and how their LaunchAgents, defaults, cluster DNS and collector are set up.
topics:
  - "[[Device collector]]"
created: 2026-11-24T20:45
---

# The Mac

Role `mac` is `config.mac.toml`, this Mac's own apps and login items, plus the modules its set lists. Nothing loads because the machine is a Mac: another Mac takes the same modules.

## Work

A work Mac declares `env = ["mac", "work"]` (`DOTFILES_ENV=mac,work install.sh`): the `mac` set, then the `work` role, whose `config.work.toml` overrides the identity vars and adds the work casks. The `macos` module's casks stay out of it — they are what any Mac takes; the MacBook's own are in `config.mac.toml`.

| Module | Holds |
| --- | --- |
| `macos` | what only a Mac has: its utilities (Raycast, OrbStack, BetterDisplay, Switch…), their login items, Rosetta on Apple silicon, the Proton Pass ssh agent under launchd, and the `defaults write` preferences |
| `zen`, `vscode`, `obsidian`, `anki`, `ghostty` | the apps other roles run too, here as casks |
| `zsh` | the shell |

| `wireguard` | the home tunnel's config and the WireGuard app, through `mas` |
| `k8s-dns` | the cluster's zone through `/etc/resolver` |
| `miroir-collector` | the [device collector](https://github.com/h-wb/handbook/blob/main/Systems/Device%20collector.md), hourly |

## Packages

mise installs `brew:` formulae and `brew-cask:` casks without requiring Homebrew. On Apple silicon it uses `/opt/homebrew`, where an existing Homebrew sees and manages the packages. The `macos` module holds the casks any Mac takes and installs Rosetta before packages if it is missing, on Apple silicon only (its hook checks the CPU); the MacBook's own casks are in `config.mac.toml`, so a work Mac takes `macos` without them.

Switch comes from its upstream cask. On the first apply, mise adopts an identical existing `Switch.app` in place to preserve its macOS permissions. A different build needs to be moved out of `/Applications` before mise can install the cask.

Sign in to the App Store before the first apply. The `wireguard` module adds `/opt/homebrew/bin` to the apply task's `PATH` so bootstrap can find `mas` for Mac App Store packages. A direct `mise bootstrap` needs that directory on its inherited `PATH`.

## SSH key

The `macos` module generates `~/.ssh/id_ed25519` on the first apply if missing (a `post-dotfiles` hook). To let the pc log in from here, copy the pubkey into the repo once — `cp ~/.ssh/id_ed25519.pub ~/.dotfiles/conf.d/ssh/home/.ssh/mac.pub` and commit — the `sshd` module's `[bootstrap.ssh.authorized_keys.hugo]` reads it from the clone. `Host pc` in `~/.ssh/config` (vars `ssh_pc_host`/`ssh_pc_user`) then uses this local key.

## LaunchAgents

- mise names every agent `dev.mise.<key>`, whatever the key says.
- LaunchAgents call `~/.local/bin/mise` directly because launchd's `PATH` has no mise shims. The Proton Pass agent uses `mise exec` to find the installed `pass-cli` and listens at its default socket. The collector uses `mise run` to start its task.
- Env and logs are the agent's own `environment`, `stdout_path` and `stderr_path` keys (launchd appends).
- `SSH_AUTH_SOCK` points at the Proton Pass agent's socket here only, so Linux needs no override.
- `mise doctor project` checks that the Proton Pass agent answers on that socket and has a key loaded, without printing fingerprints.

## Login items

`[bootstrap.settings.macos.login_items]` is additive (what an app registered itself stays) and combined across files: the `macos` module's sit in `conf.d/macos/mise.macos.toml`, this Mac's in `config.mac.toml`, next to the casks that install them. List only apps a cask here installs: mise adds the path as written.

## Defaults

`conf.d/macos/mise.macos.toml` declares preferences by domain under `[bootstrap.settings.macos.defaults]`. The `[[bootstrap.settings.macos.defaults_entries]]` entries take typed TOML values, use `path` to address literal keys inside a shared dictionary, and use `host = "current"` for `-currentHost`. Raycast and Switch pick up changes on their next launch.

## Cluster DNS

The MacBook resolves the internal zone through the cluster's k8s-gateway.

```sh
sudo dscacheutil -flushcache; sudo killall -HUP mDNSResponder   # after the address changes, or lookups keep the old answer
```

- `/etc/resolver/k8s-gateway` is a `[bootstrap.files]` template in the `k8s-dns` module over two bootstrap secrets: the zone (`SECRET_DOMAIN`) and the gateway's address (`K8S_GATEWAY_IP`). A missing one aborts the run before anything is written. The file is not named after the zone, because keys are not templated and the domain is never committed: the zone is its `domain` line, which `resolver(5)` reads in place of the name.
- Doctor `k8s-dns` reads the zone back from the installed file, so it needs no secret; with a live Proton Pass session it also compares the file with the secrets. It fails when a file named after the zone exists, since that one keeps its own nameserver; the `final` hook removes the one an older layout left.

## The collector

mise installs `miroir-collector` from a Miroir release tag (`collector-vX.Y.Z`) and renders its JSON config at bootstrap, with the server's address built from `SECRET_DOMAIN` as a bootstrap secret. The LaunchAgent runs `mise run --quiet miroir:collect` every hour; that task runs the collector under the folder's own `fnox.toml`, which injects each source's delivery token at run time. A token missing from Proton Pass fails the whole run, so add it before the source. The Mac's default Proton Pass session must be live: the agent never prompts. The program itself: [collector/README.md](https://github.com/h-wb/miroir/blob/main/collector/README.md).

## Permissions to grant by hand

Apps this repo installs ask on first launch:

- Full Disk Access: Ghostty
- Accessibility: Plexamp, Raycast, Switch
- Screen Recording: ScreenMemory (Switch only for thumbnails, which are off)

(not checked: these depend on the apps' current versions)
