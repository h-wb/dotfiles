---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-05
summary: How the neko desktop pod is provisioned at every pod start, what survives a pod roll, and how its Anki stays reachable.
topics:
  - "[[Notes vault]]"
created: 2026-11-24T20:50
---

# The neko desktop

`ghcr.io/m1k1o/neko/intel-kde` in the cluster: Debian, user `neko`, passwordless sudo, supervisord as pid 1, so no systemd and no launchd. Role `desktop-pod` is `config.desktop-pod.toml` (apt basics, locale, time zone, login shell) plus the modules its set lists: the shared modules, `person` with `person-pod`, `fish`, `starship`, `kde` with `kde-desktop-pod`, and the apps `zen`, `vscode`, `obsidian` and `anki`, each with its `-desktop-pod` combination. The pod itself is defined in home-ops. One desktop environment everywhere: the pod runs the same KDE Plasma as CachyOS, and the `kde` module holds what they share.

## What survives

Only `/home/neko` is on a volume. `/usr` and `/etc` are wiped at every pod roll; never mount a volume over them (an empty `/usr` leaves no binaries).

- apt (`[bootstrap.packages]`) is reinstalled at every start, so the list stays short.
- The terminal is Konsole, from that apt list (`kde-desktop-pod`): the image installs `kde-full` without recommends, and Konsole is only a recommend. Its font, MesloLGS Nerd Font Mono for the starship prompt, is a locked `http:` tool of the same module, linked into `~/.local/share/fonts`. Open it from the menu; Ctrl+Alt+T is a global shortcut, and `kglobalaccel` does not run in this container. Ghostty can't run here: neko's X server has no DRI3, so its OpenGL context fails, even with software GL.
- GUI apps are `[tools]`, since `~/.local/share/mise` is on the volume. Not brew (it installs outside the volume, and Linux casks are fonts only), not apt (wiped), not flatpak (bubblewrap needs a user namespace, and a sandboxed VS Code cannot see the mise tools). Use `github:` or a pinned `http:` with a `[platforms]` table (an app whose GitHub "latest" is the wrong artifact).
- To add one: in the app's module (`conf.d/vscode/` is the model), a combination `mise.<app>-desktop-pod.toml` with the `[tools]` entry, its apt libraries, and the `.desktop` template under `home/.local/share/applications/` as the module's dotfile group, then both names in the `desktop-pod` set. Electron apps still launch with `--no-sandbox` (the pod's seccomp blocks user namespaces, whatever the desktop), and their libraries ship in the intel-kde image.
- The login shell and the time zone are image state, so the role's `desktop-pod:shell` and `desktop-pod:tz` re-apply them at every run. The shell is not `[bootstrap.user] login_shell`: mise runs `chsh` without sudo, and Debian asks for a password the pod user does not have. The modules' setup (KDE's xset and mime key, Anki's `supervisorctl update`) runs from their own `final` hooks after it; the KDE settings and shortcuts are merge edits applied in the dotfiles phase, so a roll picks them up.

## Provisioning

```mermaid
flowchart TD
  I["init container: 1. mise bootstrap --from …?ref=DOTFILES_REF"] -->|master| D["~/.dotfiles"]
  D --> S["app container: neko's supervisord, after X"]
  S --> A["program dotfiles: dotfiles-bootstrap run"]
  A --> B["2. mise run apply --unattended"]
  B --> M{Proton Pass session?}
  M -->|live| SE[secrets: bootstrap under fnox]
  M -->|none, nothing to lose| FR[fresh: bootstrap without secrets]
  M -->|none, secrets on disk| PR[protect: bootstrap without dotfiles]
```

- The two steps every machine runs ([docs/mise.md](../mise.md#one-bootstrap-two-steps)), from home-ops' `components/dotfiles`. Step 1, the checkout of `DOTFILES_REF`, runs in an init container before the desktop starts. Step 2, `mise run apply --unattended`, runs once per pod start from a program in neko's supervisord (home-ops' `neko/app/dotfiles.conf`), after X and before Plasma, because apt, `/etc`, sudo and `xset` need the app container (the launchd equivalent; `[bootstrap.linux.systemd.units]` is useless without systemd). Its status lines reach the pod's log; mise's go to `~/.local/state/dotfiles.log`; doctor `pod-start` reports the last start.
- mise comes from the `ghcr.io/jdx/mise` image, mounted at `/opt/mise` and first on `PATH`: the shims point at it.
- `~/.dotfiles` is moved to `DOTFILES_REF` at every start; a local change stops the move, and the pod runs the previous commit (`stale`). Edit this repo in `~/Repositories/dotfiles`, which every machine clones (`config.toml`).
- `fresh` is what gives a new volume its shell config. That is why the shared templates take no `[bootstrap.secrets]`: one missing secret would abort the whole run.
- The KDE merge edits apply in the dotfiles phase and the `kde-desktop-pod` hook (xset, one mime key) needs no D-Bus either, so both also work from a bare `kubectl exec`.
- pass-cli keeps its key in the kernel keyring by default, which the pod's seccomp blocks. The `person-pod` combination sets `PROTON_PASS_KEY_PROVIDER=fs`, keeping it on the volume, and the run at each pod start logs in from `PASS_CLI_PAT`. Never set `seccompProfile: Unconfined`.
- The volume is `reclaimPolicy: Delete` under a pruning Flux Kustomization in home-ops; its only backstop is the daily backup to the NAS defined there (not checked from here).

## GitHub

None on purpose: git work happens in code-server. Public repos clone without credentials, and private ones are not cloned here ([docs/mise.md](../mise.md): bootstrap clones public repos only). For a one-off, `gh auth login` in Konsole, then `gh auth setup-git`.

## Anki

`conf.d/anki/mise.anki-desktop-pod.toml`. supervisord keeps Anki running so n8n reaches AnkiConnect on `:8765` and the tool gateway reaches the AnkiMCP add-on on `:3141`; home-ops has both Services. No task and no script: each add-on is a dotfile, a real folder in `~/.local/share/Anki2/addons21/` of links to the installed version's files (`symlink-each`, `meta.json` excluded) plus its own `meta.json`, a 0600 template holding its key. The add-ons are installed before they're linked because the apply is `mise run apply`, which installs the role's tools before bootstrap starts; bootstrap's dotfiles step comes before its tools step and fails on a missing source. The `final` hook runs `supervisorctl update anki`, which starts Anki on a rolled pod.

- Bind `0.0.0.0` only with a key: `ANKICONNECT_API_KEY` and `ANKIMCP_API_KEY` in the pod's env, from home-ops' `neko-secret` (Bitwarden items `neko` and `toolhive`, the values n8n and ToolHive send). Without them each add-on stays on localhost.
- `update_enabled: false`, or Anki's updater deletes the linked add-on.
- AnkiMCP's `http_allowed_hosts` lists the Service name the gateway dials; any other host gets a 421 (a wrong key is a 403).
- The `.ankiaddon` tool entry needs `format = "zip"`.
- AnkiMCP's folder links its version folder (`…/http-anki-mcp-server/0.40.0`), so a bump edits that path with the version and URL. Through `latest`, a symlink, mise would link the folder whole and `meta.json` would land in mise's install folder. AnkiConnect's `latest/plugin` is a real folder, so it follows bumps on its own.
- A key is JSON-encoded into its `meta.json`, so any character is safe. A pod start without a session renders no dotfile, so an empty key never replaces a good file.
- supervisord and the menu entry both run Anki's mise shim, with no wrapper script: the shim applies the module's `[env]` (`QTWEBENGINE_DISABLE_SANDBOX`, as the pod blocks Chromium's sandbox), and Anki's output goes to `/var/log/neko/anki.log`. Nothing waits for the Qt libraries: after a pod roll, `anki.conf` (image state) only exists once the bootstrap has installed them.
- Doctor: `anki-connect`, `anki-mcp`.

## Obsidian

`conf.d/obsidian/mise.obsidian-desktop-pod.toml`. The desktop menu launches Obsidian directly through its mise shim with `--no-sandbox` because the pod blocks Chromium's sandbox. The vault comes from Obsidian Sync. Workflows write through home-ops' `default/obsidian-vault` to the [notes vault](https://github.com/h-wb/handbook/blob/main/Systems/Notes%20vault.md).
