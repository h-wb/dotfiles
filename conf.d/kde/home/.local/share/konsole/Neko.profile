# The `kde-desktop-pod` Konsole profile: symlinked to ~/.local/share/konsole/Neko.profile
# and made Konsole's default by the konsolerc merge edit in
# mise.kde-desktop-pod.toml. Symlinked, not
# copied: this file is the source of truth, and changes made in the GUI
# preferences are meant to be lost on the next bootstrap rather than silently
# diverge.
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
