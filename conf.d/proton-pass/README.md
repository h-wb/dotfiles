---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-04
summary: How each machine's Proton Pass session is logged in and kept alive, so repos never log in, and how the vaults and token grants are laid out.
topics:
  - "[[Workshop]]"
created: 2026-11-03T10:57
---

# Managed Proton Pass sessions

This folder defines the global `proton:login` task and its `proton-login` template, loaded on every machine class. Repositories do not log in and do not choose a session: they read secrets through fnox, with the machine's own `pass-cli` session.

| Machine | Session | Logged in |
| --- | --- | --- |
| A workstation | The owner's account session | By `scripts/pass-preflight` before `mise run apply`, or `pass-cli login` |
| Paseo pods | `paseo-<scope>`, with the pod's token | At every start (`paseo:pass-login`), and again by the pod's `pass-cli` when the 2-hour token session has ended ([paseo](../paseo/README.md)) |

A session opened with a personal access token lasts 2 hours, and pass-cli does not keep the token to renew it. fnox only offers its own login in a terminal, after a prompt, so in a pod the renewal is `conf.d/paseo/bin/pass-cli`: on pass-cli's "there is no session" it runs `proton:login` for the pod's session and runs the command once more. mise puts that folder ahead of every tool's own `pass-cli`, so it covers fnox and every repo.

To log a named session in by hand: `mise -C ~ run proton:login <session>`.

```mermaid
flowchart TD
  T[proton:login] --> K{token}
  K -->|macOS| KC["Keychain service pass-cli-&lt;session&gt;"]
  K -->|Linux| ENV[PROTON_PASS_TOKEN]
  KC --> F{fingerprint matches a healthy session?}
  ENV --> F
  F -->|yes| R[reuse]
  F -->|no| L[log in again]
  K -->|missing| C[clear this session, fail]
  L -->|rejected| C
```

- The session name selects `$HOME/.local/state/pass-cli/<session>` and, on macOS, the `pass-cli-<session>` Keychain service of the current user. Linux uses `PROTON_PASS_TOKEN` from the pod environment. Tokens are never task arguments, and a failed Keychain lookup never falls back to another environment's token.
- The task fingerprints the selected token, reuses a matching healthy session, and logs in again on rotation or expiry. Missing or rejected credentials clear that named session and fail the task; other sessions are left alone.
- The template holds a machine-wide task lock, `proton-pass-login`, which every task extending it inherits: two agents logging in at once take turns instead of clearing a session under each other.
- This manages cached authentication only. Token grants define access: separate session directories do not narrow a shared token. Revoke a superseded token in Proton Pass too.

`scripts/pass-preflight` is separate: the workstation's interactive account login before `mise run apply`. It tries the stored session, then `PASS_CLI_PAT` (no terminal needed), then `pass-cli login` unless `DOTFILES_NO_LOGIN` is set or there is no terminal. It does not use these named sessions.

Do not add repository-specific login scripts, item grants, share or item ID maps, per-scope fnox profiles for a repo, or another login implementation.

## Vaults: named by who reads them

The layout below is kept in Proton Pass itself (not checked from here).

| Vault | Read by | Holds |
| --- | --- | --- |
| `Personal` | the owner | personal logins |
| `Homelab` | the owner | homelab service web logins |
| `Machines` | the owner's machines' dotfiles and CLIs | kubeconfigs, SSH, WireGuard, the GitHub workstation token, agent gateway keys, Anki |
| `Automation General` | the general Paseo pod, plus the workstation tokens of the repos it works on | everything agents read: miroir and the other repos the general pod works on. Not home-ops' bootstrap or Talos secrets, which are in `Machines` |
| `Aliases` | the alias service | email aliases |

- If an agent may read an item, it lives in `Automation General`. If a machine needs it, `Machines`. Everything else is the owner's. An item two readers need goes in the narrower reader's vault, and the broader token gets a grant on it too. No folders.
- The private pod needs no secret today, so it has no vault. The day it does, that vault is `Agents Private`.
- Each token gets a vault grant, so every repo keeps one readable map (`pass://Automation General/talos-cluster/token`). Machine item names are lowercase kebab-case (`github-workstation`, `kubernetes-gateway`); `toolhive` and `memini` keep one field per scope (`general`, `private`; see `conf.d/ai/fnox.toml`).
- Routine agent tokens are viewer only. Reorganising items takes a short-lived token with write grants, never installed as a workload's runtime token. An agent session cannot manage grants: they are given from the owner's own session.
