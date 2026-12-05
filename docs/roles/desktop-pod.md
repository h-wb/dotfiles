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

`ghcr.io/m1k1o/neko/intel-kde` in the cluster: Debian, user `neko`, passwordless sudo, supervisord as pid 1, so no systemd and no launchd. Role `desktop-pod` is `config.desktop-pod.toml` (apt basics, locale, time zone, login shell, fonts) plus the modules its set lists: the shared modules with `git-desktop-pod`, `person`, `pod`, `fish`, `kde` with `kde-desktop-pod`, and the apps `zen`, `vscode`, `obsidian` and `anki`, each with its `-desktop-pod` combination. The pod itself is defined in home-ops. One desktop environment everywhere: the pod runs the same KDE Plasma as CachyOS, and the `kde` module holds what they share.

## What survives

Only `/home/neko` is on a volume. `/usr` and `/etc` are wiped at every pod roll; never mount a volume over them (an empty `/usr` leaves no binaries).

- apt (`[bootstrap.packages]`) is reinstalled at every start, so the list stays short.
- GUI apps are `[tools]`, since `~/.local/share/mise` is on the volume. Not brew (it installs outside the volume, and Linux casks are fonts only), not apt (wiped), not flatpak (bubblewrap needs a user namespace, and a sandboxed VS Code cannot see the mise tools). Use `github:` or a pinned `http:` with a `[platforms]` table (an app whose GitHub "latest" is the wrong artifact).
- To add one: in the app's module (`conf.d/vscode/` is the model), a combination `mise.<app>-desktop-pod.toml` with the `[tools]` entry, its apt libraries, a `.desktop` template and its `[dotfiles]` line, then both names in the `desktop-pod` set. Electron apps still launch with `--no-sandbox` — the pod's seccomp blocks user
  namespaces, whatever the desktop — and their libraries ship in the intel-kde
  image; doctor `electron-libs` fails if a future image drops them.
- The login shell and the time zone are image state, so the role's `desktop-pod:shell` and `desktop-pod:tz` re-apply them at every run. The modules' setup (`kde:setup`, `kde-desktop-pod:settings`, `anki:setup`) runs from their own `final` hooks after it; the KDE settings themselves are merge edits applied in the dotfiles phase, so a roll picks them up.

## Provisioning

```mermaid
flowchart TD
  I["init container: 1. mise bootstrap --from …?ref=DOTFILES_REF"] -->|master| D["~/.dotfiles"]
  D --> S["Plasma session starts"]
  S --> A["/etc/xdg/autostart/dotfiles-bootstrap.desktop"]
  A --> B["2. mise run apply --unattended"]
  B --> M{Proton Pass session?}
  M -->|live| SE[secrets: bootstrap under fnox]
  M -->|none, nothing to lose| FR[fresh: bootstrap without secrets]
  M -->|none, secrets on disk| PR[protect: bootstrap without dotfiles]
```

- The two steps every machine runs ([docs/mise.md](../mise.md#one-bootstrap-two-steps)), from home-ops' `components/dotfiles`. Step 1, the checkout of `DOTFILES_REF`, runs in an init container before the desktop starts. Step 2, `mise run apply --unattended`, runs from a system XDG autostart entry inside the session, because apt and the Plasma settings need it (the launchd equivalent; `[bootstrap.linux.systemd.units]` is useless without systemd). The log is `~/.local/state/dotfiles.log`; doctor `pod-start` reports the last start.
- mise comes from the `ghcr.io/jdx/mise` image, mounted at `/opt/mise` and first on `PATH`: the shims point at it.
- `~/.dotfiles` is moved to `DOTFILES_REF` at every start; a local change stops the move, and the pod runs the previous commit (`stale`). Edit this repo in `~/Repositories/dotfiles`, which every machine clones (`config.toml`).
- `fresh` is what gives a new volume its shell config. That is why the shared templates take no `[bootstrap.secrets]`: one missing secret would abort the whole run.
- The KDE merge edits apply in the dotfiles phase and the rest of `kde-desktop-pod:settings` (xset, one mime key) needs no D-Bus either, so both also work from a bare `kubectl exec`; the KWin switcher call in `kde:kwin-switcher` needs the session and skips from `kubectl exec`.
- pass-cli keeps its key in the kernel keyring by default, which the pod's seccomp blocks. Layer `pod` sets `PROTON_PASS_KEY_PROVIDER=fs`, keeping it on the volume, and a session-start run logs in from `PASS_CLI_PAT`. Never set `seccompProfile: Unconfined`.
- The volume is `reclaimPolicy: Delete` under a pruning Flux Kustomization in home-ops; its only backstop is the daily backup to the NAS defined there (not checked from here).

## GitHub sign-in

The `git-desktop-pod` combination in `conf.d/git/` configures Git's HTTPS helper and the mise wrapper for `gh` to share a short-lived GitHub App user token from fnox. The app must be installed on the repositories you use, with the required permissions. In Konsole (Ctrl+Alt+T), authorize the lease the first time or when GitHub asks you to sign in again.

```sh
fnox -c "$HOME/.config/fnox/neko-github.toml" lease create github
gh auth status --hostname github.com
```

KDE Wallet stores the refresh token on the home volume. Create or unlock the wallet if Plasma prompts. Verify Git access with `git fetch` from a private GitHub repository that the app can access.

## Anki

`conf.d/anki/mise.anki-desktop-pod.toml`. supervisord keeps Anki running so n8n reaches AnkiConnect on `:8765` and the tool gateway reaches the AnkiMCP add-on on `:3141`; home-ops has both Services. No task and no script: each add-on is a dotfile, a real folder in `~/.local/share/Anki2/addons21/` of links to the installed version's files (`symlink-each`, `meta.json` excluded) plus its own `meta.json`, a 0600 template holding its key. A `pre-dotfiles` hook installs the two add-ons first: the dotfiles step fails on a missing source, and it runs before tools install. The `final` hook runs `supervisorctl update anki`, which starts Anki on a rolled pod.

- Bind `0.0.0.0` only with a key: Proton Pass `Machines/anki-connect` and `Machines/anki-mcp`, the second also in the `toolhive` Bitwarden secret as `ANKIMCP_API_KEY`.
- `update_enabled: false`, or Anki's updater deletes the linked add-on.
- AnkiMCP's `http_allowed_hosts` lists the Service name the gateway dials; any other host gets a 421 (a wrong key is a 403).
- The `.ankiaddon` tool entry needs `format = "zip"`.
- AnkiMCP's folder links its version folder (`…/http-anki-mcp-server/0.40.0`), so a bump edits that path with the version and URL. Through `latest`, a symlink, mise would link the folder whole and `meta.json` would land in mise's install folder. AnkiConnect's `latest/plugin` is a real folder, so it follows bumps on its own.
- A key is JSON-encoded into its `meta.json`, so any character is safe. A pod start without a session renders no dotfile, so an empty key never replaces a good file.
- supervisord and the menu entry both run Anki's mise shim, with no wrapper script: the shim applies the module's `[env]` (`QTWEBENGINE_DISABLE_SANDBOX`, as the pod blocks Chromium's sandbox), and Anki's output goes to `/var/log/neko/anki.log`. Nothing waits for the Qt libraries: after a pod roll, `anki.conf` (image state) only exists once the bootstrap has installed them.
- Doctor: `anki-connect`, `anki-mcp`.

## Obsidian

`conf.d/obsidian/mise.obsidian-desktop-pod.toml`. The desktop menu launches Obsidian directly through its mise shim with `--no-sandbox` because the pod blocks Chromium's sandbox. The vault comes from Obsidian Sync. Workflows write through home-ops' `default/obsidian-vault` to the [notes vault](https://github.com/h-wb/handbook/blob/main/Systems/Notes%20vault.md).
