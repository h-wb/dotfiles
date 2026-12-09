---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-05
summary: What the Paseo agent pods take from this repo, how they apply it at every start, and the one file they share with home-ops.
topics:
  - "[[Workshop]]"
created: 2026-11-24T21:00
---

# The Paseo pods

The [workshops](https://github.com/h-wb/handbook/blob/main/Systems/Workshop.md): one pod per scope, general and private. Both declare the same environment, `agent-pod,paseo-overlay`, and `PASEO_DATA_SCOPE` names the scope. They take no `person` module, so no kubeconfigs, credentialed CLIs or `apply` tasks. How the pods are built, what each can reach and how scopes are kept apart is home-ops': [paseo/README.md](https://github.com/h-wb/home-ops/blob/main/kubernetes/apps/main/llm/paseo/README.md).

## What this role gives them

- The agents' tool and memory servers, from the `agents` module and its `agents-agent-pod` combination, like on every machine: the scope's gateway, its memini and the Chromium sidecar's `chrome-devtools` ([agents](../../conf.d/agents/README.md)). Vibe uses its own Mistral provider with the pod's Vibe CLI key, billed to the Vibe plan rather than through the model gateway ([keys](../../conf.d/agents/README.md#keys)).
- The skills only a pod can use: the `agents-agent-pod` combination declares `orchestrate` and `paseo-workspace-hygiene` from [h-wb/skills](https://github.com/h-wb/skills), beside the three every machine takes, in the same two folders ([agents](../../conf.d/agents/README.md#skills)). The private pod takes them too.
- CLIs (node 24 from `config.toml`, as 26 needs a library the image lacks), the repos agents work on in `~/Repositories`, `bashrc` (module `bash`) and the starship prompt (module `starship`). `trusted_config_paths` covers `~/Repositories` and `~/.paseo/worktrees`, since an untrusted repo config fails every shim run.
- `[bootstrap.repos]` with a `ref` are put back on their base branch at every start when clean, as agents work in Paseo worktrees. A `ref` makes the init container fetch, so only public repos have one.
- Git identity: the general pod commits as the bot, the private pod as the owner.
- Proton Pass: one session per scope, `paseo-<scope>`, logged in by `agent-pod:pass-login`, which extends the shared template ([proton-pass](../../conf.d/proton-pass/README.md)).

## Provisioning

```mermaid
flowchart LR
  I["tools init container"] -->|"dotfiles-bootstrap fetch-all: mise -E agent-pod,paseo-overlay bootstrap --from dotfiles.git?ref=pin"| D["~/.dotfiles (emptyDir)"]
  D --> R[rendered home]
  E["/etc/paseo/config/paseo.json"] -->|paseo-overlay| P["~/.paseo/config.json"]
  R --> A[app container]
  P --> A
```

- home-ops' `tools` init container runs the hook every pod shares, `dotfiles-bootstrap fetch-all` ([components/dotfiles](https://github.com/h-wb/home-ops/blob/main/kubernetes/components/dotfiles/README.md)): step 1 alone, a full locked `mise -E agent-pod,paseo-overlay bootstrap --from` at `DOTFILES_REF`; a failure logs a line and the pod starts. The pods hold no secrets, so there is no `mise run apply`. `--save-env` writes the declaration into the checkout for the app container, and mise's output goes to `~/.local/state/dotfiles.log`. The private pod adds `--skip=repos,task`, so it clones no repos and runs no login.
- Each start installs the latest agent CLIs beside the old ones, and once filled the general pod's 50Gi home: its bootstrap could not extract the new ones. The role's `agent-pod:prune` task runs `mise prune --yes` and `uv cache prune`; the `final` hook calls it, not the `bootstrap` task, because the private pod skips `task`. Configs in `~/Repositories` and the Paseo worktrees are tracked, so the versions they pin stay.
- The tools phase fetches the pinned skills from GitHub. The `agents` module syncs both agent folders in its `post-tools` hook. This also runs on the private pod, which skips `repos` and `task`.
- `~/.dotfiles` is an `emptyDir`, cloned fresh at `DOTFILES_REF` at every start and read-only in the app container, because `--update` only fast-forwards: an agent's commit there once blocked the pod. Edit dotfiles in `~/Repositories/dotfiles`, in a Paseo worktree.
- Shims link to the mise that made them, so mise is the jdx/mise image mounted at `/opt/mise` in every container, first on `PATH`. The image tag is the mise version: keep it at or above `min_version`.
- Never set `MISE_CONFIG_DIR=~/.dotfiles` there: through the real directory, mise rewrites the lock sidecar paths, and the checkout is read-only anyway. The link is enough.
- `paseo-overlay` is its own module, declared by the pods after their set, because a merge with a missing source is an error. It merges that file into `~/.paseo/config.json`. That path, `PASEO_DATA_SCOPE` and the URL and key variables are the whole contract with home-ops.
- No sshd: terminals come from Paseo, admin shells from `kubectl exec`.
