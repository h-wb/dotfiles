# The `kde-desktop-pod` Konsole profile, copied to ~/.local/share/konsole/Neko.profile
# (mode = "copy") and made Konsole's default by the kde-desktop-pod:settings task.
# This file is the source of truth: konsole's GUI edits land in the copied file and
# are reset on the next bootstrap, and the pod's ~/.dotfiles checkout stays clean.
#
# Command is what actually makes fish the shell here. `chsh` is applied too
# (the desktop-pod:shell task), but /etc/passwd is image state and resets on every pod
# roll, whereas this file is on the PVC — so this is the reliable half.
#
# ColorScheme is the DarkPlus.colorscheme dotfile: VS Code's Dark+ ANSI set,
# so the terminal and the editor agree.
[Appearance]
ColorScheme=DarkPlus
Font=MesloLGS NF,11
[General]
Command=/usr/bin/fish -l
Name=Neko
Parent=FALLBACK/
TerminalColumns=120
TerminalRows=34
