---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-25
summary: How the owner's code-server pod is provisioned from this repo at every start, and what its shell, Git and Proton Pass rely on.
created: 2026-11-24T21:05
---

# The code-server pod

The owner's own environment in the cluster: `ghcr.io/coder/code-server`, Debian, user `coder`, in a browser behind the cluster's login. The owner works there as themselves (`gh auth login`). Role `editor-pod` is `config.editor-pod.toml`, only what is about this image (the fish binary and git's `gh` helper), plus the modules its set lists: the shared ones, `person` with `person-pod`, `bash`, `fish`, `starship`, `code-server` (the editor's terminal profile) and `pc-access`.

## Provisioning

home-ops' `dotfiles` Component ([README](https://github.com/h-wb/home-ops/blob/main/kubernetes/components/dotfiles/README.md)) runs the two steps every machine runs ([docs/mise.md](../mise.md#one-bootstrap-two-steps)) in the init container, at every start:

1. The checkout: `mise -E editor-pod bootstrap --from …?ref=$DOTFILES_REF --update --save-env --only final-hook` moves the `~/.dotfiles` clone to home-ops' `DOTFILES_REF`, `master` (cloning it on a fresh volume) and saves the environment. A local change stops the move; the pod then runs the previous commit and reports it `stale`.
2. `mise run apply --unattended`. With a live Proton Pass session it applies everything under fnox. Without one it applies what needs no secret: `fresh` on a new volume, or `protect`, without dotfiles, once secrets are on disk.

- mise comes from the `ghcr.io/jdx/mise` image, mounted at `/opt/mise` and first on `PATH` in both containers, because the shims point at it. The editor starts its terminals with a reset `PATH`, so the `fish` module's `editor-pod.fish` adds it back. Its tag must stay at or above `min_version`.
- The log is `~/.local/state/dotfiles.log`, the previous start's `dotfiles.log.1`, and the status `~/.local/state/dotfiles.status`, `RESULT MODE DATE COMMIT`: `ok`, `degraded` without secrets, `error`, `stale`, or `running` when the apply was stopped before it finished (a timeout, out of memory). Doctor `pod-start` (`person-pod`) reads it. Only the status line reaches the init container's log, since pod logs are readable by the agents' cluster tools.
- Edit this repo in `~/Repositories/dotfiles`, which every machine clones (`config.toml`) (the `dotfiles` alias opens it).

`master` runs with the owner's token in the pod from its next start, so it takes a pull request and the owner's approval (ruleset `default-branch`). Rollback is in the Component's README.

To take a newer `master` without a restart: `mise run sync`. Pods do not restart when `master` moves.

## Reaching the PC

`ssh pc` and `pc-apply` come from the `pc-access` module ([pc](pc.md#ssh-access)). code-server needs a key pair of its own: `ssh-keygen -t ed25519` once, in its terminal. The private key stays on its volume, and the public key is listed in the `sshd` module's `authorized_keys` (`conf.d/sshd/home/.ssh/authorized_keys`) for the PC to trust.

## What it relies on

- Proton Pass: one token, from the pod's Bitwarden secret `editor-pod`, as `PROTON_PASS_TOKEN`; `apply --unattended` logs the default session in with it, and every repo reads that session. Never the Paseo pod's token. The `person-pod` combination keeps pass-cli's key on the volume (`PROTON_PASS_KEY_PROVIDER=fs`).
- Shell: fish from the `fish` module, with `editor-pod.fish` linked only for this role. The image has none, so the binary is fish's own static build (`github:fish-shell/fish-shell`, pinned) in the home volume. The image's login shell is bash and `/etc` does not survive a roll, so the editor's terminal starts fish by its install path, set in the Machine `settings.json`; the User one stays the settings UI's. Not the shim: a shim exits 1 in a folder whose mise config errors, leaving no terminal to fix it from.
- SSH (home-ops' code-server sidecar) lands in bash as a login shell, and Debian's `/etc/profile` resets `PATH`. The `bash` module's `.bash_profile`, linked only for this role, puts `/opt/mise` back and sources `.bashrc`, which activates mise; `exec fish` from there gives the editor's shell.
- GitHub: git uses `gh auth git-credential`, with `gh` by its shim path because the editor's own git has no mise on `PATH`. The helper is the role's `git_github_helper` var in `config.editor-pod.toml`.
- Credentials live on the volume and in its backups: rotate them rather than rely on deletion.
