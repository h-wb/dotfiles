---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-25
summary: What the CachyOS gaming desktop gets from this repo, and the KDE and keyboard fixes that are easy to undo by mistake.
created: 2026-11-24T20:55
---

# The CachyOS desktop

A real Arch box: KDE Plasma, fish, NVIDIA, systemd, a monitor and a projector. Role `pc` is `config.pc.toml` plus the modules its set lists: `person`, `fish`, `starship`, `kde`, `xremap`, `gaming`, `sshd`, `wake-on-lan`, and the apps `zen` and `ghostty` (pacman packages; Ghostty's config is the Mac's). None of neko's limits apply: apps are `pacman:` packages, services are systemd units, and the firewall is ufw through `[bootstrap.linux.firewall]`. sudo needs a password there, so run an apply over `ssh -t`.

## What it holds

- Git work happens in code-server. Public repos still clone on the PC without a sign-in. Applying the PC role removes the old plaintext `~/.git-credentials` file, but does not revoke any tokens it held.
- Only what was added after the installer, read from `/var/log/pacman.log` (install dates are useless: a full `-Syu` reset them). Theme, cursor, animation speed and the fish prompt are CachyOS's `/etc/skel` defaults; do not declare them. The `fish` module's `config.fish` loads `pc.fish` (linked only for this role, a profile variant), which sources CachyOS's own fish config and sets `dotfiles_native_prompt`, so CachyOS keeps its greeting and prompt instead of starship. Switching to starship is the owner's call. `pacman -Qm` lib32 entries are orphans.
- The packages needed are in the CachyOS repo, so setup needs no AUR helper.
- The machine boots into the Steam Big Picture session; leaving it lands on the Plasma login.
- Ctrl+Alt+D leaves Big Picture even when the projector is off. CachyOS's `gamescope-xbindkeys.service` reads the binding from `/etc/xbindkeysrc`, which the `gaming` module manages.

## Gamescope

Forcing Gamescope to composite each frame (`gamescopectl composite_force 1`) avoids the broken, stuttering Steam image seen with NVIDIA's display path. The `gaming` module sets it twice, and only for standalone Gaming Mode; Plasma's display settings are left alone:

- `90-force-composition.conf`, a drop-in for `gamescope-session.service`, sets `gamescope_composite_force=true`, so the first frames composite.
- `~/.config/gamescope/scripts/force-composition.lua` sets it again after every painted frame. Steam writes `GAMESCOPE_COMPOSITE_FORCE` = 0 on Gamescope's root window once it starts, and Gamescope takes that over the startup value, so the drop-in alone is undone. To check: `journalctl --user -b -u gamescope-session.service | grep force-composition.lua` shows the script loaded, and `xprop -display "$(sed -n 's/^DISPLAY=//p' "$XDG_RUNTIME_DIR/gamescope-environment")" -root GAMESCOPE_COMPOSITE_FORCE` can still read 0: the property is Steam's, the script overrides it.

## Steam shortcuts

Non-Steam apps in the Steam library are declared in `conf.d/gaming/steam-shortcuts.toml`: a name and the program to run (`exe`, optionally `start_dir`). Ludo is the first, through its mise shim so a bump keeps the shortcut.

- Steam keeps them in `~/.local/share/Steam/userdata/<account>/config/shortcuts.vdf`, a binary file it reads when it starts and writes back when it exits. So the `gaming` module doesn't write it at apply: its `steam-launcher.service` drop-in runs `conf.d/gaming/tasks/steam-shortcuts.py` before Steam starts in Gaming Mode. A new shortcut appears at the next start of Gaming Mode.
- The script adds a missing name to every account that has signed in, and resets the `Exe` and `StartDir` of one it finds by name. It leaves every other shortcut alone, and doesn't remove one dropped from the list. It writes nothing while Steam runs.
- Doctor `steam-shortcuts` runs it with `--check`.

## Updates

Like every machine ([docs/mise.md](../mise.md#every-machine-follows-master)), the PC's `~/.dotfiles` runs `master` and applies locked. The tasks are the `person` module's; `person-pc` only changes what `upgrade` runs first:

- `mise run sync` (`pc-apply` from the Mac or code-server): `mise bootstrap --from …?ref=master --update` fast-forwards `~/.dotfiles` and stops on a local change, then `mise run apply` runs with `MISE_LOCKED=1`. Edit the dotfiles in a clone, never in `~/.dotfiles`.
- `mise run upgrade` (`pc-upgrade`): `cachy-update`, then `sync`. `cachy-update` is CachyOS's updater (a fork of arch-update): pacman, the AUR through `paru`, and Flatpak. Then it offers to remove orphans and stale cache, and flags a pending reboot or services to restart. It asks before each step, so it runs in a terminal (`ssh -t`).
- Not mise's pacman upgrade: that is `pacman -Sy` plus the declared packages, a [partial upgrade](https://wiki.archlinux.org/title/System_maintenance#Partial_upgrades_are_unsupported) Arch does not support.
- Tools are never upgraded on the PC itself: `mise run bump` where you commit, then `sync`.
- `cachy-update`'s own timer (`arch-update.timer`) keeps checking daily and its tray icon notifies; the timer only checks, it doesn't update.
- Firmware is separate: `fwupdmgr refresh && fwupdmgr update`.

## SSH access

The Mac and code-server reach the PC with `ssh pc` and apply it with `pc-apply`: `ssh -t pc`, then `mise run sync` on the PC ([Updates](#updates)). The PC applies itself as it would locally, with its own Proton Pass session and sudo's password over the tty.

- **Clients** take the `pc-access` module. It reads the PC's address and login from Proton Pass at apply time (`Machines/pc-ssh`, fields `host` and `username`, in `fnox.toml`), and the `ssh` module's config renders `Host pc` only where they're set. Neither value is committed.
- **Keys**: the `sshd` module renders `~/.ssh/authorized_keys` from `conf.d/sshd/home/.ssh/authorized_keys`, which is the whole list: the Mac's key for the PC (the Proton Pass item `Machines/pc-ssh`, which also holds the PC's `host` and `username`, offered by the Mac's Proton Pass ssh agent) and code-server's own key pair (made with `ssh-keygen -t ed25519` there; its private key stays on code-server's volume). A key not listed is removed at the next apply. It's a dotfile rather than `[bootstrap.ssh.authorized_keys.<user>]` because that table is keyed by the account's name, and the trade-off is that mise's lockout check doesn't apply, so keep the key you log in with in the list.
- **Server**: the `sshd` module runs sshd with keys only (a drop-in in `/etc/ssh/sshd_config.d/`: no passwords, no root login). The drop-in is written in the files step but takes effect in the services step, after the ssh step has authorized the keys. Check with `sudo sshd -T | grep -E 'passwordauth|permitroot'`.
- **Firewall**: ufw denies all inbound connections except ssh (TCP 22) from the private ranges (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`): committed, and nothing about the home network's own range. mise leaves a managed rule it no longer declares in place, so an older home-network rule still allows its ports until removed by hand (`sudo ufw status numbered`, then `sudo ufw delete <n>`).

Nothing about SSH goes in `config.local.toml`.

## Wake-on-LAN

Home Assistant's Wake on LAN integration wakes the PC: a button, added in its UI with the wired card's MAC address (`nmcli -g GENERAL.HWADDR device show <card>`), which never goes in a repo. The packet is a broadcast on the home network, so the Mac on WireGuard and code-server press that button rather than send it.

The PC has two settings to make it listen: in the BIOS, waking from PCI-E on and ErP off (once, by hand); in Linux, the `wake-on-lan` module's NetworkManager drop-in, so the card is still armed when the PC shuts down. Its value is `64`, the magic-packet flag: NetworkManager reads this global default as a number, and ignores a word such as `magic` without an error. It arms the card when the connection comes up, so it takes effect at the next boot or `sudo nmcli general reload conf && sudo nmcli device reapply <card>`. `mise doctor` checks it in sysfs (`/sys/class/net/<card>/device/power/wakeup`), since `ethtool` needs root to read it.

## KDE

- Settings are `[dotfiles]` merge edits (`format = "ini"`) in the `kde` module, not links and not `kwriteconfig6`: Plasma and other apps rewrite those rc files and `mimeapps.list` themselves, so the keys are deep-merged in at every apply and read at the next login.
- Global shortcuts are a merge edit on `kglobalshortcutsrc`'s `[kwin]` section in the `kde` module: Ctrl+Tab and Ctrl+\` (Cmd+Tab and Cmd+\`, Command sends Ctrl) on KWin's window switchers. A held Cmd+Tab cannot be a remap (xremap would release the modifier), which is why the switcher itself listens on Ctrl. On Plasma 6 Wayland kglobalaccel lives inside KWin, so the file is read at the next login — on neko's X11 every roll is a fresh session, so it always applies there.

## A Mac keyboard: xremap

The `xremap` module's `config.yml`, the KDE build from mise, run by the `dev.mise.xremap` user unit bound to the Plasma session, so the gamescope session gets a plain keyboard.

- The keyboard's Ctrl, Win and Alt act as Control, Option and Command. Command sends Ctrl in apps (so Ctrl+C and the like work) and Super in terminals, where it maps to Ctrl+Shift; the physical Control stays a real Ctrl. Steam games (`/^steam_app_/`) are left out.
- Key names are evdev (`LeftBrace`, `PageUp`, `SysRq` for Print Screen), not X11 keysyms.
- App names are KWin's resourceClass. To list them, load a throwaway KWin script that `print`s `workspace.windowList()` and read the journal.
- Device access is a udev `uaccess` rule for that keyboard only, not the `input` group, which would expose every input device. udev rules only apply on device add/change, so the rule `notify`s the `xremap-udev` oneshot system unit (`[bootstrap.services]`, `on_change = "restart"`): when mise writes the rule it reloads the rules and re-triggers the input subsystem. No script re-runs it.
