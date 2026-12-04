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

# The Macs

`macos` is the platform env, active on any Mac; `personal` is the MacBook's class (layer `workstation`, `personal`, then the feature `miroir-collector`). Four folders hold them:

| Folder | Loads on | Holds |
| --- | --- | --- |
| `conf.d/macos/` | any Mac (`mise.macos-arm64.toml`: Apple silicon) | casks, zsh, the Proton Pass ssh agent, WireGuard |
| `conf.d/personal/` | the MacBook | its own apps, login items and cluster DNS |
| `conf.d/macos-defaults/` | any Mac | `defaults write`, declared; a platform folder, not a feature, since unapply never reverts a default |
| `conf.d/miroir-collector/` | feature `miroir-collector`, in set `personal` | the [device collector](https://github.com/h-wb/handbook/blob/main/Systems/Device%20collector.md), hourly |

## Packages

mise installs `brew:` formulae and `brew-cask:` casks without requiring Homebrew. On Apple silicon it uses `/opt/homebrew`, where an existing Homebrew sees and manages the packages. The `macos-arm64` layer installs Rosetta before packages if it is missing.

Sign in to the App Store before the first apply. The `personal` environment adds `/opt/homebrew/bin` to the apply task's `PATH` so bootstrap can find `mas` for Mac App Store packages. A direct `mise bootstrap` needs that directory on its inherited `PATH`.

## LaunchAgents

- mise names every agent `dev.mise.<key>`, whatever the key says.
- LaunchAgents call `~/.local/bin/mise` directly because launchd's `PATH` has no mise shims. The Proton Pass agent uses `mise exec` to find the installed `pass-cli` and listens at its default socket. The collector uses `mise run` to start its task.
- Env and logs are the agent's own `environment`, `stdout_path` and `stderr_path` keys (launchd appends).
- `SSH_AUTH_SOCK` points at the Proton Pass agent's socket here only, so Linux needs no override.
- `mise doctor project` checks that the Proton Pass agent answers on that socket and has a key loaded, without printing fingerprints.

## Login items

`[bootstrap.settings.macos.login_items]` is additive (what an app registered itself stays) and combined across files: every Mac's sit in `mise.macos.toml`, the MacBook's in `conf.d/personal/mise.personal.toml`, next to the casks that install them. List only apps a cask here installs: mise adds the path as written.

## Defaults

`conf.d/macos-defaults/` is the scalar table plus `[[bootstrap.macos.defaults_entries]]` for the rest: `value` takes real TOML types, `path` addresses one key inside a shared dict (components are literal, dots do not separate), `host = "current"` is `-currentHost`. Those five fields are the whole schema. There is no `killall`: Raycast and Switch would be quit and left dead.

## Cluster DNS

The MacBook resolves the internal zone through the cluster's k8s-gateway.

```sh
sudo dscacheutil -flushcache; sudo killall -HUP mDNSResponder   # after the address changes, or lookups keep the old answer
```

- `/etc/resolver/k8s-gateway` is a `[bootstrap.files]` template in `conf.d/personal/mise.personal.toml` over two bootstrap secrets: the zone (`SECRET_DOMAIN`) and the gateway's address (`K8S_GATEWAY_IP`). A missing one aborts the run before anything is written. The file is not named after the zone, because keys are not templated and the domain is never committed: the zone is its `domain` line, which `resolver(5)` reads in place of the name.
- Doctor `k8s-dns` reads the zone back from the installed file, so it needs no secret; with a live Proton Pass session it also compares the file with the secrets. It fails when a file named after the zone exists, since that one keeps its own nameserver; the `final` hook removes the one an older layout left.

## The collector

mise installs `miroir-collector` from a Miroir release tag (`collector-vX.Y.Z`) and renders its JSON config at bootstrap, with the server's address built from `SECRET_DOMAIN` as a bootstrap secret. The LaunchAgent runs `mise run --quiet miroir:collect` every hour; that task runs the collector under the folder's own `fnox.toml`, which injects each source's delivery token at run time. A token missing from Proton Pass fails the whole run, so add it before the source. The Mac's default Proton Pass session must be live: the agent never prompts. The program itself: [collector/README.md](https://github.com/h-wb/miroir/blob/main/collector/README.md).

## Permissions to grant by hand

Apps this repo installs ask on first launch:

- Full Disk Access: Ghostty
- Accessibility: Plexamp, Raycast, Switch
- Screen Recording: ScreenMemory (Switch only for thumbnails, which are off)

(not checked: these depend on the apps' current versions)
