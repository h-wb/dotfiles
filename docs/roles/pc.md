---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-25
summary: What the CachyOS gaming desktop gets from this repo, and the KDE and keyboard fixes that are easy to undo by mistake.
created: 2026-11-24T20:55
---

# The CachyOS desktop

A real Arch box: KDE Plasma, fish, NVIDIA, systemd, a monitor and a projector. Role `pc` is `config.pc.toml` (its editor and git's `store` helper) plus the modules its set lists: `person`, `fish`, `kde`, `xremap`, `gaming`, `sshd`, and the apps `zen` and `ghostty` (pacman packages; Ghostty's config is the Mac's). None of neko's limits apply: apps are `pacman:` packages, services are systemd units, and the firewall is ufw through `[bootstrap.linux.firewall]`. sudo needs a password there, so run an apply over `ssh -t`.

## What it holds

- Only what was added after the installer, read from `/var/log/pacman.log` (install dates are useless: a full `-Syu` reset them). Theme, cursor, animation speed and the fish prompt are CachyOS's `/etc/skel` defaults; do not declare them. The `fish` module's `config.fish` loads `pc.fish` (linked only for this role, a profile variant), which sources CachyOS's own fish config and sets `dotfiles_native_prompt`, so CachyOS keeps its greeting and prompt instead of starship. Switching to starship is the owner's call. `pacman -Qm` lib32 entries are orphans.
- The packages needed are in the CachyOS repo, so setup needs no AUR helper.
- The machine boots into the Steam Big Picture session; leaving it lands on the Plasma login.
- Ctrl+Alt+D leaves Big Picture even when the projector is off. CachyOS's `gamescope-xbindkeys.service` reads the binding from `/etc/xbindkeysrc`, which the `gaming` module manages.

## SSH access

The Mac and code-server reach the PC with `ssh pc` and apply it with `pc-apply`: `ssh -t pc`, then `mise run apply` on the PC. The PC applies itself as it would locally, with its own clone, its own Proton Pass session, and sudo's password over the tty. Update its clone with git first (`ssh pc git -C .dotfiles pull --ff-only`); nothing pulls.

- **Clients** take the `pc-access` module. It reads the PC's address and login from Proton Pass at apply time (`Machines/pc-ssh`, fields `host` and `username`, in `fnox.toml`), and the `ssh` module's config renders `Host pc` only where they're set. Neither value is committed.
- **Keys**: each client's public key is committed under `conf.d/ssh/home/.ssh/`: `mac.pub` (a key of its own for the PC, the Proton Pass item `Machines/pc-ssh`, which also holds the PC's `host` and `username`; the Mac's Proton Pass ssh agent offers it) and `editor-pod.pub` (code-server's own key pair, made with `ssh-keygen -t ed25519` there; its private key stays on code-server's volume). The PC trusts them through `[bootstrap.ssh.authorized_keys.<user>]` in its untracked `config.local.toml`, keyed by the login account, which is why that stays out of the repo (`config.local.toml.example`). `mode = "ensure"` adds the declared keys and keeps the others.
- **Server**: the `sshd` module runs sshd with keys only (a drop-in in `/etc/ssh/sshd_config.d/`: no passwords, no root login). The drop-in is written in the files step but takes effect in the services step, after the ssh step has authorized the keys. Check with `sudo sshd -T | grep -E 'passwordauth|permitroot'`.
- **Firewall**: ufw denies all inbound connections until `config.local.toml` allows the home network (a literal `source`, which takes no template and is never committed).

Check for drift with `mise bootstrap ssh status`, or preview with `mise bootstrap ssh apply --dry-run`.

## KDE

- Settings are `[dotfiles]` merge edits (`format = "ini"`) in the `kde` module, not links and not `kwriteconfig6`: Plasma and other apps rewrite those rc files and `mimeapps.list` themselves, so the keys are deep-merged in at every apply and read at the next login.
- Global shortcuts are a merge edit on `kglobalshortcutsrc`'s `[kwin]` section in the `kde` module: Ctrl+Tab and Ctrl+\` (Cmd+Tab and Cmd+\`, Command sends Ctrl) on KWin's window switchers. A held Cmd+Tab cannot be a remap (xremap would release the modifier), which is why the switcher itself listens on Ctrl. On Plasma 6 Wayland kglobalaccel lives inside KWin, so the file is read at the next login — on neko's X11 every roll is a fresh session, so it always applies there.

## A Mac keyboard: xremap

`xremap/config.yml`, the KDE build from mise, run by the `dev.mise.xremap` user unit bound to the Plasma session, so the gamescope session gets a plain keyboard.

- The keyboard's Ctrl, Win and Alt act as Control, Option and Command. Command sends Ctrl in apps (so Ctrl+C and the like work) and Super in terminals, where it maps to Ctrl+Shift; the physical Control stays a real Ctrl. Steam games (`/^steam_app_/`) are left out.
- Key names are evdev (`LeftBrace`, `PageUp`, `SysRq` for Print Screen), not X11 keysyms.
- App names are KWin's resourceClass. To list them, load a throwaway KWin script that `print`s `workspace.windowList()` and read the journal.
- Device access is a udev `uaccess` rule for that keyboard only, not the `input` group, which would expose every input device. udev rules only apply on device add/change, so the rule `notify`s the `xremap-udev` oneshot system unit (`[bootstrap.services]`, `on_change = "restart"`): when mise writes the rule it reloads the rules and re-triggers the input subsystem. No script re-runs it.

