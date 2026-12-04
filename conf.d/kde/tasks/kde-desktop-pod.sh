# The `kde-desktop-pod:settings` task: the KDE settings only the neko pod needs.
# kwriteconfig6 writes single keys, needs no D-Bus; Plasma reads them at the
# next login (the running session is told with reconfigure below). Writes land
# in ~/.config, on the PVC.
set -u
k() { kwriteconfig6 "$@" || echo "[warn] kwriteconfig6 $*"; }

# Reap links a removed module left behind (xfce's terminalrc): they point into
# the mise config dir but no longer exist there, and mise does not remove them.
find "$HOME/.config" -xtype l -lname "$HOME/.config/mise/*" -delete 2>/dev/null || true

# mise keeps an existing symlink-to-source as-is, so drop the old symlink at
# the profile target; the next dotfiles apply then copies it as a real file.
[ -L "$HOME/.local/share/konsole/Neko.profile" ] && rm -f "$HOME/.local/share/konsole/Neko.profile"

# ── Fonts ──────────────────────────────────────────────────────────────────
# Sans 10 / MesloLGS NF 11, as on the other desktops. Rendering (slight
# hinting, no subpixel) comes from the fonts.conf dotfile: the desktop is
# re-encoded as video, and subpixel fuzz is what an encoder wastes bitrate on.
k --file kdeglobals --group General --key font "Sans,10"
k --file kdeglobals --group General --key fixed "MesloLGS NF,11"

# ── Window manager ─────────────────────────────────────────────────────────
# Compositing is pure CPU cost when the "screen" is a gstreamer pipeline
# (X11 only; a Wayland session ignores the key). One workspace: a pod that
# rolls constantly should come back to a known desktop.
k --file kwinrc --group Compositing --key Enabled false
k --file kwinrc --group Desktops --key Number 1

# ── Never blank, never lock ────────────────────────────────────────────────
# Nobody sits at this screen; a blanked display just streams black.
for p in AC Battery LowBattery; do
	k --file powerdevilrc --group "$p" --group Display --key DimDisplayWhenIdle false
	k --file powerdevilrc --group "$p" --group Display --key TurnOffDisplayWhenIdle false
done
k --file kscreenlockerrc --group Daemon --key Autolock false
k --file kscreenlockerrc --group Daemon --key LockOnResume false
# xset the X server itself (no -dpms: the pod's Xvfb has no DPMS extension).
command -v xset >/dev/null 2>&1 && xset s off || echo "[warn] could not disable X blanking"

# ── Keyboard ───────────────────────────────────────────────────────────────
k --file kcminputrc --group Keyboard --key KeyRepeat repeat
k --file kcminputrc --group Keyboard --key RepeatDelay 200
k --file kcminputrc --group Keyboard --key RepeatRate 40

# ── Default apps ───────────────────────────────────────────────────────────
# The browser and the file manager are set by kde:settings; the editor is
# neko's own (the `code` shim vscode-desktop-pod installs).
k --file mimeapps.list --group "Default Applications" --key text/plain code.desktop

# ── Terminal ───────────────────────────────────────────────────────────────
# Konsole's default profile (the Neko.profile dotfile): fish as the shell.
k --file konsolerc --group "Desktop Entry" --key DefaultProfile Neko.profile

qdbus6 org.kde.KWin /KWin reconfigure >/dev/null 2>&1 || true

echo "[ok] kde-desktop-pod settings applied"
