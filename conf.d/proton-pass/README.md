---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-05
summary: How a machine logs in to Proton Pass through one shared named-session task, why a repo carries no login, and how the vaults and token grants are laid out.
topics:
  - "[[Workshop]]"
created: 2026-11-03T10:57
---

# Managed Proton Pass sessions

This folder defines the global `proton-login` mise task template and the `proton:login` task, loaded on every role (the module is in every set). They log the machine in: a pod's bootstrap extends the template (`agent-pod:pass-login`), and `proton:login <session>` logs a named session in by hand.

A repository carries no login and names no session. Its `fnox.toml` holds references, its tasks are granted what they read, and fnox reads Proton Pass with the machine's session: your account's on a workstation, which `mise run apply` logs in (`scripts/pass-preflight`), or a Paseo pod's `paseo-<scope>`, which `config.agent-pod.toml` sets as `PROTON_PASS_SESSION_DIR` for every repo. So no repo depends on a dotfiles task, and each loads where dotfiles is missing (CI, anyone else's machine):

```toml
[settings]
experimental = true

[secrets.fnox]

[tasks.deploy]
secrets = ["DEPLOY_TOKEN"]  # fetched from fnox.toml when deploy starts, redacted from its output
run = "..."
```

Proton Pass holds what lives nowhere else. A secret the cluster already holds is read from the cluster with fnox's `kubernetes` provider, never copied into a vault, and needs no login: [decision](https://github.com/h-wb/handbook/blob/main/Decisions/2026-11-30%20A%20secret%20the%20cluster%20holds%20is%20read%20from%20the%20cluster.md).

To log a named session in by hand, from anywhere: `mise -C ~ run proton:login <session>`.

```mermaid
flowchart TD
  T["proton:login, agent-pod:pass-login"] --> K{token}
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

Do not add a login task or session to a repository, repository-specific login scripts, item grants, share or item ID maps, per-scope fnox profiles for a repo, or another login implementation. A repo's map is its own `fnox.toml`.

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
- Each token gets a vault grant, so every repo keeps one readable map (`pass://Automation General/talos-cluster/token`). Machine item names are lowercase kebab-case (`github-workstation`, `kubernetes-gateway`); The agents' gateway and memini keys are not here: the wrappers read them from the cluster ([agents](../agents/README.md#keys)).
- Routine agent tokens are viewer only. Reorganising items takes a short-lived token with write grants, never installed as a workload's runtime token. An agent session cannot manage grants: they are given from the owner's own session.
