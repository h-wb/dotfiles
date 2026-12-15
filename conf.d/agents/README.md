---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-25
summary: How the agents' tool and memory servers and keys are defined once here and rendered per scope on every machine, and which skills every machine takes.
topics:
  - "[[Workshop]]"
  - "[[Tool gateway]]"
  - "[[Agent memory]]"
  - "[[Model gateway]]"
created: 2026-11-08T15:03
---

# agents

The tool and memory servers every agent connects to and its keys, defined once for every machine, and the skills every machine takes from [h-wb/skills](https://github.com/h-wb/skills). Which scope may reach what, and why, is the handbook's: [Workshop](https://github.com/h-wb/handbook/blob/main/Systems/Workshop.md), [Tool gateway](https://github.com/h-wb/handbook/blob/main/Systems/Tool%20gateway.md), [Agent memory](https://github.com/h-wb/handbook/blob/main/Systems/Agent%20memory.md). This page is how this folder renders it.

`mise.agents.toml` is the module, in every set; a combination env, listed right after it, changes an agent's config where its path or key source differs.

```text
mise.agents.toml            all machines: the scopes, Claude Code, Codex and Vibe (merged), the skills every machine takes
mise.agents-person.toml     workstations: public URLs, the agent wrappers, OpenCode's model gateway profile
mise.agents-agent-pod.toml  Paseo pods: in-cluster URLs, OpenCode's config, Vibe's models, the pods' own skills
fnox.toml                   the agents' only secrets, one profile per scope plus OpenCode's
config/                     the agents' config templates
```

## Scopes

Each agent's scope decides both its servers and its keys: a `*_scope` var in `mise.agents.toml`, one fnox profile per scope.

| Scope | Agents | Rendered servers |
| --- | --- | --- |
| `general` | Claude Code, Codex | `toolhive` on the general gateway, `memini` with its `shared-workstation` key |
| `private` | Vibe | `toolhive` on the private gateway, `memini` with its `workstation` key |

```mermaid
flowchart LR
  V["vars.&lt;agent&gt;_scope"] --> T["config/&lt;agent&gt; template"]
  V --> W["wrapper: fnox -P &lt;scope&gt;"]
  U["mcp_&lt;scope&gt;_url, memini_url"] --> T
  T -->|merge| F["agent's own config file"]
  W -->|MCP_API_KEY, MEMINI_API_KEY| A[agent process]
  F --> A
```

- Server names carry no scope (`toolhive`, `memini`): the URL, or for memini the key, says which. The templates render the same keys for every agent.
- Claude Code reaches memini through the memini plugin, not a plain server: it adds the session hooks, the `/memini:*` skills and a namespace per project. `config/claude-settings.json` declares it: the marketplace pinned to `memini_plugin_ref`, the server's release, the plugin enabled, and `MEMINI_BASE_URL`. Claude Code installs it, or follows a new pin, by itself at session start; `CLAUDE_CODE_SYNC_PLUGIN_INSTALL` makes a headless session wait for that instead of starting without it. OpenCode's memini plugin follows the same pin. A private pod's read-only `general_memory` stays a plain server, as one plugin carries one key.
- memini is connected directly, not through the gateway: the gateway hides its tools behind `find_tool` and `call_tool`, and memory tools should be in view.
- Where the pod env has `MEMINI_GENERAL_URL` and a read-only `MEMINI_GENERAL_API_KEY` (home-ops gives both to the private pod), every agent gets a third server, `general_memory`: private agents read general memory and never write it.
- On the pods every agent takes the pod's scope (`PASEO_DATA_SCOPE`), and also gets `chrome-devtools` on the Chromium sidecar.
- OpenCode on a workstation gets no tool servers: its profile carries only the model gateway key.
- claude.ai (web, phone) is out of reach: its connectors call from Anthropic's cloud and want OAuth, and the gateways are internal with a static key.

Every agent file is a merge, so what the agent wrote itself stays. Renaming a rendered server therefore leaves the old one behind: remove it with the agent's own command (`claude mcp remove -s user <old>`, `codex mcp remove <old>`), not by editing the file. Vibe's servers are an array, which a merge replaces whole, so `config/vibe.toml` holds all of them: add one there, not with `vibe mcp add`.

## Domain

Never committed. Workstations build the public URLs from `SECRET_DOMAIN`, which `mise run apply`'s fnox resolves from Proton Pass (repo `fnox.toml`). Outside `apply` it is empty and the gateway and memini servers are left out; every agent file is merged, so that keeps what the last `apply` wrote. Do not add a default domain or a `[bootstrap.secrets]` entry for it: neko's `fresh` mode renders without secrets on purpose. The pods need no domain: they use in-cluster service names.

## Keys

No rendered file holds a key. Off the cluster, every agent reads its gateway key from `MCP_API_KEY` and memini's from `MEMINI_API_KEY`, whatever its scope.

- Workstations: mise `[wrappers]` for `claude`, `codex`, `vibe` and `opencode` run them under `fnox -c conf.d/agents/fnox.toml -P <profile> exec`, so changing a scope moves servers and keys together. The wrappers intercept at PATH level, so a launch from a shell, a script, an IDE or launchd is covered alike ([docs/mise.md](../../docs/mise.md#behaviour-worth-knowing)).
- The explicit `-c` turns off fnox's directory search, so neither the repo's `fnox.toml` nor a project's reaches an agent. A global `~/.config/fnox/config.toml` would still load, so none is kept.
- Every profile defines every variable, so one the parent shell exports is always replaced; a variable a profile must not pass is `env = false`.
- The scopes' keys are the cluster's Kubernetes Secrets, read through fnox's `kubernetes` provider (`k8s`), so no vault keeps a copy: the `workstation` key of `mcp-api-keys` in each scope's namespace (`llm-shared` for general, `llm-private`) and the `shared-workstation` and `workstation` keys of `memini-secret` in `llm`, which home-ops fills from Bitwarden, and OpenCode's `api-key` of `litellm-workstation`, which its litellm operator writes. fnox uses the `KUBECONFIG` the `person` module sets, which a wrapper gets from the global `[env]` even when launchd starts it.
- For the scoped agents an unreachable API server or a missing key fails only that server (`--if-missing warn`). OpenCode's profile uses `--if-missing error`, as without its key it has no model.
- Pods: no gateway key. They call the gateways' in-cluster services (`mcp_auth = "network"`), and home-ops admits only that scope's pod. `MEMINI_API_KEY` comes from the pod env. Vibe, which Paseo runs over ACP (`vibe-acp`, registered in home-ops' `paseo.json`), skips the model gateway: it uses its own `mistral` provider and built-in models with the pod's `MISTRAL_API_KEY`, a Vibe CLI key, so it bills to the Vibe plan, not to the API (`config/vibe-plan.toml`). The addresses default to today's services and the pod env can set them (`TOOLHIVE_URL`, `MEMINI_BASE_URL`, `CHROME_CDP_URL`), so renaming a service needs no change here.
- Not covered: a client that runs its own bundled copy of an agent instead of the one on PATH.

Ruled out for passing keys: `[shell_alias]` (interactive shells only, not IDEs or launchd), Claude's `headersHelper` (Claude only), `fnox proxy` (starts the program itself; intercepts all agent traffic; refuses the gateway's private address without `allow_private`), `fnox activate` (the keys in every shell's env).

## OpenCode on a workstation

Plain `opencode` uses the model gateway's HTTPS route for its built-in OpenAI catalogue, with its own virtual key, the `api-key` of the `litellm-workstation` Secret in `llm`, which home-ops' litellm operator writes. Remove any OpenAI account saved in OpenCode first, or it takes precedence. After `mise run apply`, set OpenCode to a private server on each workstation:

```sh
"$(mise which opencode)" service set disabled true
```

This stops the shared server; the wrapper resolves the key at each launch and the private server inherits it. Pairing needs the shared server and is unavailable in this mode. A key saved earlier in the shared service is cleared with `"$(mise which opencode)" service unset env LITELLM_API_KEY`. The model picker is not filtered by the gateway, so it lists models the key cannot use. Paseo keeps its own config and key.

## Skills

The skills live in [h-wb/skills](https://github.com/h-wb/skills). Mise 2026.12.3 declares them by name and pins each one to a commit and checksum in the corresponding module lockfile.

| Place | Skills | Declaration and lockfile |
| --- | --- | --- |
| Every machine and pod | `handbook`, `board`, `tool-gateway` | `mise.agents.toml`, `mise.agents.lock` |
| Paseo pods also | `orchestrate`, `paseo-workspace-hygiene` | `mise.agents-agent-pod.toml`, `mise.agents-agent-pod.lock` |

The tools phase of bootstrap fetches the locked skills. The module's `post-tools` hook then syncs them into `~/.agents/skills` (Codex, OpenCode, Vibe) and `~/.claude/skills` (Claude Code). `--prune` removes mise-owned links for skills that no longer apply. The hook stops without syncing when a declared skill was not fetched. Other links and directories, including Claude's `synced` and Paseo's own skills, stay in place.

Update the pins with `mise -E agent-pod skills upgrade` and review the two lockfiles. To change which machines get a skill, update its `[skills]` declaration here and refresh the affected lockfile with `mise -E agent-pod lock --global`. The assistant still gets its skills through home-ops. A procedure for one repo belongs in that repo's `.agents/skills/`.

## What home-ops supplies

The pods run this repo's bootstrap at every start, so home-ops uses these definitions without copying them. It supplies only the inputs, `PASEO_DATA_SCOPE` and the URL and key variables, and keeps what is pod-specific in its own `config/` per scope: Paseo's providers (`paseo.json`) and OpenCode's models and providers (`opencode.json` through `OPENCODE_CONFIG`, layered over the global file rendered here; OpenCode merges both server lists). See [paseo/README.md](https://github.com/h-wb/home-ops/blob/main/kubernetes/apps/main/llm/paseo/README.md) in home-ops.
