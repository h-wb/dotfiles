# Login shells (ssh): Debian's /etc/profile resets PATH, so put the image's mise back.
PATH="/opt/mise/usr/local/bin:$HOME/.local/bin:$PATH"
. ~/.bashrc
