---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-03
summary: How a machine logs its Proton Pass sessions in at apply through one shared task, what a repo declares, and how the vaults and token grants are laid out.
topics:
  - "[[Workshop]]"
created: 2026-11-03T10:57
---

# Managed Proton Pass sessions

This folder defines the global `proton:login` task and its `proton-login` task template, loaded on every machine class. A machine logs its sessions in when it is applied. A repository does not log in: it names its session, and pass-cli and fnox read that one.

```toml
[env]
PROTON_PASS_SESSION_DIR = "{{env.HOME}}/.local/state/pass-cli/{{ vars.pass_session | default(value='home-ops') }}"
```

| Machine | Sessions it logs in at apply | Token |
| --- | --- | --- |
| Paseo pods | `paseo-<scope>`, the one session every repo there uses (`vars.pass_session`) | `PROTON_PASS_TOKEN` |
| The MacBook (`personal`) | `home-ops` | Keychain service `pass-cli-home-ops` |
| code-server | `home-ops`, when the pod has a token | `PROTON_PASS_TOKEN` |

A session lasts until its token is rotated or revoked. Then apply again, or log that session in by hand: `mise -C ~ run proton:login home-ops`. A new repo session on a machine is one more line in that machine's `bootstrap` task.

A repo whose session no machine logs in still does it itself, by extending the template, never with its own script:

```toml
[tasks."pass:login"]
extends = "proton-login"
env.PROTON_PASS_LOGIN_SESSION = "obsidian-workspace"

[tasks.deploy]
depends = ["pass:login"]
# secrets = [...]  # resolved only when deploy starts, after authentication
run = "..."
```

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
- In a repo that logs in by itself, secret-consuming tasks depend on the login, so the credential is checked before fnox fetches their secrets.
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
