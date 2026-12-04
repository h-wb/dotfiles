---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-25
summary: How the neko desktop pod is provisioned at every session start, what survives a pod roll, and how its Anki stays reachable.
topics:
  - "[[Notes vault]]"
created: 2026-11-24T20:50
---

# The neko desktop

`ghcr.io/m1k1o/neko/xfce` in the cluster: Debian, user `neko`, passwordless sudo, supervisord as pid 1, so no systemd and no launchd. Role `neko` is `config.neko.toml` (apt basics, locale, time zone, login shell, fonts) plus the modules its set lists: the shared modules with `git-neko`, `workstation`, `pod`, `fish`, `xfce`, `electron`, and the apps `zen`, `vscode`, `obsidian` and `anki`, each with its `-neko` combination. The pod itself is defined in home-ops.

## What survives

Only `/home/neko` is on a volume. `/usr` and `/etc` are wiped at every pod roll; never mount a volume over them (an empty `/usr` leaves no binaries).

- apt (`[bootstrap.packages]`) is reinstalled at every start, so the list stays short.
- GUI apps are `[tools]`, since `~/.local/share/mise` is on the volume. Not brew (it installs outside the volume, and Linux casks are fonts only), not apt (wiped), not flatpak (bubblewrap needs a user namespace, and a sandboxed VS Code cannot see the mise tools). Use `github:` or a pinned `http:` with a `[platforms]` table (an app whose GitHub "latest" is the wrong artifact).
- To add one: in the app's module (`conf.d/vscode/` is the model), a combination `mise.<app>-neko.toml` with the `[tools]` entry, its apt libraries, a `.desktop` template and its `[dotfiles]` line, then both names in the `neko` set. Electron apps also need the `electron` module (`REQUIRES` in the tests).
- The login shell and the time zone are image state, so the role's `neko:shell` and `neko:tz` re-apply them at every run. The modules' setup (`xfce:settings`, `anki:setup`) runs from their own `final` hooks after it.

## Provisioning

```mermaid
flowchart TD
  I["init container: 1. mise bootstrap --from …?ref=DOTFILES_REF"] -->|master| D["~/.dotfiles"]
  D --> S[XFCE session starts]
  S --> A["/etc/xdg/autostart/dotfiles-bootstrap.desktop"]
  A --> B["2. mise run apply --unattended"]
  B --> M{Proton Pass session?}
  M -->|live| SE[secrets: bootstrap under fnox]
  M -->|none, nothing to lose| FR[fresh: bootstrap without secrets]
  M -->|none, secrets on disk| PR[protect: bootstrap without dotfiles]
```

- The two steps every machine runs ([docs/mise.md](../mise.md#one-bootstrap-two-steps)), from home-ops' `components/dotfiles`. Step 1, the checkout of `DOTFILES_REF`, runs in an init container before the desktop starts. Step 2, `mise run apply --unattended`, runs from a system XFCE autostart entry inside the session, because apt and xfconf need it (the launchd equivalent; `[bootstrap.linux.systemd.units]` is useless without systemd). The log is `~/.local/state/dotfiles.log`; doctor `pod-start` reports the last start.
- mise comes from the `ghcr.io/jdx/mise` image, mounted at `/opt/mise` and first on `PATH`: the shims point at it.
- `~/.dotfiles` is moved to `DOTFILES_REF` at every start; a local change stops the move, and the pod runs the previous commit (`stale`). Edit this repo in `~/Repositories/dotfiles`, which every machine clones (`config.toml`).
- `fresh` is what gives a new volume its shell config. That is why the shared templates take no `[bootstrap.secrets]`: one missing secret would abort the whole run.
- `xfconf-query` needs the session D-Bus: it works from the autostart run and does nothing from `kubectl exec`.
- pass-cli keeps its key in the kernel keyring by default, which the pod's seccomp blocks. Layer `pod` sets `PROTON_PASS_KEY_PROVIDER=fs`, keeping it on the volume, and a session-start run logs in from `PASS_CLI_PAT`. Never set `seccompProfile: Unconfined`.
- The volume is `reclaimPolicy: Delete` under a pruning Flux Kustomization in home-ops; its only backstop is the daily backup to the NAS defined there (not checked from here).

## GitHub sign-in

The `git-neko` combination in `conf.d/git/` configures Git's HTTPS helper and the mise wrapper for `gh` to share a short-lived GitHub App user token from fnox. The app must be installed on the repositories you use, with the required permissions. In an XFCE terminal, authorize the lease the first time or when GitHub asks you to sign in again.

```sh
fnox -c "$HOME/.config/fnox/neko-github.toml" lease create github
gh auth status --hostname github.com
```

GNOME Keyring stores the refresh token on the home volume. Create or unlock the keyring if XFCE prompts. Verify Git access with `git fetch` from a private GitHub repository that the app can access.

## Anki

`conf.d/anki/mise.anki-neko.toml`. supervisord keeps Anki running so n8n reaches AnkiConnect on `:8765` and the tool gateway reaches the AnkiMCP add-on on `:3141`; home-ops has both Services. `anki:setup` is `anki:addon` (links both add-ons, writes their `meta.json`) then `anki:start` (`supervisorctl update anki`). The feature's `final` bootstrap hook runs it after neko's `bootstrap` task, which names no task of a feature.

- Bind `0.0.0.0` only with a key: Proton Pass `Machines/anki-connect` and `Machines/anki-mcp`, the second also in the `toolhive` Bitwarden secret as `ANKIMCP_API_KEY`.
- `update_enabled: false`, or Anki's updater deletes the linked add-on.
- AnkiMCP's `http_allowed_hosts` lists the Service name the gateway dials; any other host gets a 421 (a wrong key is a 403).
- The `.ankiaddon` tool entry needs `format = "zip"`.
- Doctor: `anki-connect`, `anki-mcp`.

## Obsidian

`conf.d/obsidian/mise.obsidian-neko.toml`. A desktop app, opened from the menu (`obsidian-session` adds `--no-sandbox`: this pod blocks Chromium's sandbox). The vault comes from Obsidian Sync. Workflows write to the [notes vault](https://github.com/h-wb/handbook/blob/main/Systems/Notes%20vault.md) through home-ops' `default/obsidian-vault`, not through this Obsidian.
