import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
MISE = Path(os.environ.get("MISE_TEST_BIN") or shutil.which("mise")).resolve()
# Each role and the modules it takes: miserc.toml is the only list. A role is
# config.<role>.toml, a module conf.d/<module>/mise.<module>.toml.
SETS = tomllib.loads((ROOT / "miserc.toml").read_text())["env_sets"]
ROLES = set(SETS)
MODULES = {p.name for p in (ROOT / "conf.d").iterdir() if p.is_dir()}
# A combination env, `<module>-<role-ish>` in its module's folder, follows its
# module in a set and is the one env that may override it (agents-agent-pod).
COMBINATIONS = {f.name.split(".")[1]: f.parent.name for f in (ROOT / "conf.d").glob("*/mise.*.toml")
                if f.name.split(".")[1] != f.parent.name and not f.name.endswith(".local.toml")}
# Modules a machine declares after its set, never in one (home-ops' pods).
EXTRA_MODULES = {"paseo-overlay"}


def declared(role):
    """What a machine of this role writes to miserc.local.toml."""
    return [role]


def role_envs(role):
    """Every env the declaration expands to, in order."""
    return [env for name in declared(role) for env in SETS[name]]
# mise has no dependencies between modules, so the ones that exist are here: a
# set that lists the key lists these too.
REQUIRES = {
            "bash": {"starship"},        # .bashrc runs `starship init`
            "agents-person": {"person"}}  # the agents' keys are read with person's KUBECONFIG
# Modules that are incomplete alone: a set that lists one lists exactly one of
# its combinations (the agents' URLs and keys come from agents-person or agents-agent-pod).
NEEDS_ONE_COMBINATION = {"agents"}
# Apps several roles run: one module each, and no role or other module names
# their packages. Per role: the package it installs there, or None for a tool.
APPS = {"zen": {"mac": "brew-cask:zen", "pc": "pacman:zen-browser-bin", "desktop-pod": None},
        "vscode": {"mac": "brew-cask:visual-studio-code", "work": "brew-cask:visual-studio-code", "desktop-pod": None},
        "obsidian": {"mac": "brew-cask:obsidian", "desktop-pod": None},
        "anki": {"mac": "brew-cask:anki", "desktop-pod": None},
        "ghostty": {"mac": "brew-cask:ghostty", "work": "brew-cask:ghostty", "pc": "pacman:ghostty"}}


def module_file(env):
    folder = COMBINATIONS.get(env, env)
    return f"conf.d/{folder}/mise.{env}.toml"


def leaf_keys(table, prefix=()):
    for key, value in table.items():
        if isinstance(value, dict):
            yield from leaf_keys(value, prefix + (key,))
        else:
            yield prefix + (key,)


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dotfiles-test-")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.repo = self.home / ".dotfiles"
        # symlinks=True: the catalogue's groups are links, as in a checkout.
        shutil.copytree(ROOT, self.repo, symlinks=True, ignore=shutil.ignore_patterns(
            ".git", ".DS_Store", "*.local.toml", "__pycache__"))
        self.bin = self.home / ".local/bin"
        self.bin.mkdir(parents=True)
        (self.bin / "mise").symlink_to(MISE)
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{self.bin}:/usr/bin:/bin:/usr/sbin:/sbin",
            "MISE_CONFIG_DIR": str(self.repo),
            "MISE_DATA_DIR": str(self.home / ".local/share/mise"),
            "MISE_CACHE_DIR": str(self.home / ".cache/mise"),
            "MISE_STATE_DIR": str(self.home / ".local/state/mise"),
            "MISE_SYSTEM_CONFIG_DIR": str(self.home / "system"),
            "MISE_AUTO_ENV": "false",
            "MISE_OFFLINE": "true",
            "MISE_SELF_UPDATE_AUTO": "false",
            "MISE_NOT_FOUND_AUTO_INSTALL": "false",
            "MISE_YES": "1",
            "NO_COLOR": "1",
        }
        self.select("agent-pod")

    def select(self, machine):
        # One role, as a machine declares it; miserc.toml's [env_sets] expands it.
        (self.repo / "miserc.local.toml").write_text(
            "env = " + json.dumps(declared(machine)) + "\n")
        self.stub_installed_sources()

    def stub_installed_sources(self):
        # Dotfiles that link into a tool's install folder (Anki's add-ons) need
        # it to exist; these offline tests install no tool, so stub each one.
        prefix = "~/.local/share/mise/installs/"
        for path in (self.repo / "conf.d").glob("*/mise.*.toml"):
            for entry in tomllib.loads(path.read_text()).get("dotfiles", {}).values():
                source = entry.get("source", "") if isinstance(entry, dict) else ""
                if source.startswith(prefix):
                    folder = self.home / ".local/share/mise/installs" / source[len(prefix):]
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / "__init__.py").touch()

    def run_cmd(self, *args, ok=True, env=None):
        result = subprocess.run(args, cwd=self.home, env=env or self.env,
                                text=True, capture_output=True, timeout=60)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def mise(self, *args, **kwargs):
        return self.run_cmd(str(MISE), *args, **kwargs)

    def fake(self, name, body):
        path = self.bin / name
        if path.is_symlink():
            path.unlink()
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def fake_mise(self):
        self.fake("mise", '''
printf '%s\n' "$*${MISE_ENV:+ MISE_ENV=$MISE_ENV}" >> "$HOME/mise.calls"
case "$1" in
--version) echo "${TEST_VERSION:-2026.11.1}" ;;
self-update) exit "${TEST_UPDATE_EXIT:-0}" ;;
bootstrap) [ -z "${TEST_BOOTSTRAP_KILL:-}" ] || kill -KILL "$PPID"; exit "${TEST_BOOTSTRAP_EXIT:-0}" ;;
config)
  case "${MISE_ENV:-$(cat "$HOME/.dotfiles/miserc.local.toml" 2>/dev/null)}" in
  *agent-pod*) echo "$HOME/.dotfiles/config.agent-pod.toml" ;;
  *) echo "$HOME/.dotfiles/conf.d/person/mise.person.toml" ;;
  esac ;;
which) exit 1 ;;
exec)
  export PROTON_PASS_KEY_PROVIDER=fs
  while [ "$1" != -- ]; do shift; done
  shift
  exec "$@" ;;
esac
''')

    def test_each_role_loads_its_file_and_its_modules_only(self):
        for role in SETS:
            with self.subTest(role=role):
                self.select(role)
                configs = {line.split()[0].replace("~/.dotfiles/", "")
                           for line in self.mise("config").stdout.splitlines()}
                expected = {"config.toml"} | {f"config.{name}.toml" for name in declared(role)} | {
                    module_file(env) for env in role_envs(role) if env not in ROLES}
                self.assertEqual(configs, expected)
                self.mise("tasks", "validate", "--errors-only")
                for line in self.mise("tasks", "--hidden", "--no-header").stdout.splitlines():
                    self.mise("tasks", "info", line.split()[0])

    def test_roles_and_modules_are_the_only_kinds(self):
        # The root holds the base and one file per role; conf.d holds modules,
        # each its own env (`mise.<module>.toml`) plus its combinations. No
        # folder loads without a selection: no mise.toml, no platform file.
        self.assertEqual({p.name for p in ROOT.glob("config*.toml")} - {"config.local.toml"},
                         {"config.toml"} | {f"config.{role}.toml" for role in ROLES})
        self.assertFalse(ROLES & MODULES, "a role and a module never share a name")
        for folder in sorted(ROOT / "conf.d" / name for name in MODULES):
            with self.subTest(module=folder.name):
                files = {f.name for f in folder.glob("mise*.toml") if not f.name.endswith(".local.toml")}
                self.assertIn(f"mise.{folder.name}.toml", files)
                for name in files - {f"mise.{folder.name}.toml"}:
                    self.assertTrue(name.startswith(f"mise.{folder.name}-"), name)
                listed = any(folder.name in envs for envs in SETS.values())
                self.assertTrue(listed or folder.name in EXTRA_MODULES, "in no set")
        for role, envs in SETS.items():
            with self.subTest(set=role):
                self.assertEqual(envs[0], role, "a set starts with its role")
                self.assertEqual(len(envs), len(set(envs)))
                for env in envs[1:]:
                    self.assertTrue(env in MODULES or env in COMBINATIONS, env)
                    if env in COMBINATIONS:
                        self.assertIn(COMBINATIONS[env], envs[:envs.index(env)], f"{env} before its module")

    def test_modules_bring_what_they_need(self):
        for role, envs in SETS.items():
            for env in envs:
                with self.subTest(role=role, env=env):
                    self.assertLessEqual(REQUIRES.get(env, set()), set(envs))
                    if env in NEEDS_ONE_COMBINATION:
                        mine = [e for e in envs if COMBINATIONS.get(e) == env]
                        self.assertEqual(len(mine), 1, f"{env} needs exactly one of its combinations")
        for key, needs in REQUIRES.items():
            self.assertTrue(key in MODULES or key in COMBINATIONS, key)
            self.assertLessEqual(needs, MODULES)

    def test_an_app_is_one_module_on_every_role(self):
        # Zen was once declared in three places. Each app's packages are in its
        # own folder only, selected by `os` or `env`; a role takes the module.
        def packages(path):
            return tomllib.loads(path.read_text()).get("bootstrap", {}).get("packages", {})
        for app, roles in APPS.items():
            with self.subTest(app=app):
                self.assertEqual({role for role, envs in SETS.items() if app in envs}, set(roles))
                mine = packages(ROOT / module_file(app))
                self.assertEqual(set(mine), {name for name in roles.values() if name})
                for role, name in roles.items():
                    if name is None:
                        self.assertIn(f"{app}-{role}", SETS[role])
                        continue
                    entry = mine[name] if isinstance(mine[name], dict) else {}
                    want = {"os": "macos"} if name.startswith("brew-cask:") else {"env": role}
                    self.assertEqual({k: entry.get(k) for k in ("os", "env")}, {"os": None, "env": None} | want, name)
                elsewhere = [f for f in [*ROOT.glob("config.*.toml"), *ROOT.glob("conf.d/*/mise.*.toml")]
                             if f.parent.name != app and not f.name.endswith(".local.toml")]
                for path in elsewhere:
                    self.assertFalse(set(packages(path)) & set(mine), path.name)
        # What mise makes of the selectors: a Mac's casks only on a Mac, CachyOS's
        # packages only for that role.
        def listed(role):
            self.select(role)
            out = self.mise("bootstrap", "packages", "ls", ok=False, env={**self.env, "USER": "someone"}).stdout
            return {f"{cols[0]}:{cols[1]}" for cols in (line.split() for line in out.splitlines()) if len(cols) > 1}
        casks = {name for roles in APPS.values() for name in roles.values() if name and name.startswith("brew-cask:")}
        self.assertEqual(listed("mac") & casks, casks if sys.platform == "darwin" else set())
        self.assertLessEqual({"pacman:zen-browser-bin", "pacman:ghostty"}, listed("pc"))
        # neko gets apt packages only. `os = "macos"` selects by the runner, so on
        # a Mac the casks match any role: only the `env` selectors are checked there.
        neko = listed("desktop-pod")
        if sys.platform == "darwin":
            neko -= casks
        self.assertFalse({name for name in neko if not name.startswith("apt:")}, neko)

    def test_bump_locks_every_role_and_every_person_machine_syncs_locked(self):
        # `bump` loads every set at once, so a role missing from its list would
        # never get its lockfiles bumped. Every person machine follows master
        # like a pod: the bootstrap's own --from … --update, then a locked apply.
        person = tomllib.loads((ROOT / "conf.d/person/mise.person.toml").read_text())["tasks"]
        envs = person["bump"]["run"].split(" -E ", 1)[1].split()[0].split(",")
        self.assertEqual(envs, list(SETS))
        self.assertIn("lock --global --bump", person["bump"]["run"])
        self.assertEqual(person["sync"]["env"], {"MISE_LOCKED": "1"})
        self.assertIn("?ref=master --update", person["sync"]["run"][0])
        self.assertEqual(person["sync"]["run"][1], "mise run apply")
        self.assertEqual(person["upgrade"]["run"][-1], {"task": "sync"})
        pc = tomllib.loads((ROOT / "conf.d/person/mise.person-pc.toml").read_text())["tasks"]
        self.assertEqual(set(pc), {"upgrade"})
        self.assertEqual(pc["upgrade"]["run"], ["cachy-update", {"task": "sync"}])

    def test_a_dotfile_group_lists_every_file_under_its_root(self):
        # A group deploys its whole root, listed or not: a merge source kept
        # there (VS Code's settings for the Mac) was linked into neko's home.
        for config in sorted((ROOT / "conf.d").glob("*/mise.*.toml")):
            for name, group in tomllib.loads(config.read_text()).get("dotfile_groups", {}).items():
                root = ROOT / "conf.d" / group["root"]
                listed = [target.removeprefix("~/") for target in group.get("entries", {})]
                for path in root.rglob("*"):
                    if path.is_file():
                        rel = str(path.relative_to(root))
                        with self.subTest(group=name, file=rel):
                            self.assertTrue(any(rel == entry or rel.startswith(entry + "/") for entry in listed))

    def test_no_two_envs_of_a_set_set_the_same_key(self):
        # So the order in a set cannot change the result. Hooks and login items
        # accumulate, and a combination overrides its own module on purpose.
        def keys(env):
            path = f"config.{env}.toml" if env in ROLES else module_file(env)
            table = tomllib.loads((ROOT / path).read_text())
            table.get("bootstrap", {}).pop("hooks", None)
            # Login items add up across files too.
            table.get("bootstrap", {}).get("settings", {}).get("macos", {}).pop("login_items", None)
            return set(leaf_keys(table))
        for role, envs in SETS.items():
            seen = {}
            for env in envs:
                for key in keys(env):
                    if key[0] == "dotfiles" and key[1].endswith("/*"):
                        continue  # glob targets from different folders add up (skills)
                    other = seen.setdefault(key, env)
                    if other != env and COMBINATIONS.get(env) != other:
                        self.fail(f"{role}: {'.'.join(key)} in both {other} and {env}")

    def test_no_private_address_is_committed(self):
        # The repo is public (AGENTS.md): a home range once sat in the firewall
        # rule. Tests use made-up values. The RFC 1918 networks themselves (the
        # sshd module lets ssh in from them) say nothing about any network.
        import re
        networks = r"(?!10\.0\.0\.0/8|172\.16\.0\.0/12|192\.168\.0\.0/16)"
        private = re.compile(r"\b" + networks + r"(10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)")
        skip = {".git", "vendor", "locks", "tests", "__pycache__"}
        for path in ROOT.rglob("*"):
            rel = path.relative_to(ROOT)
            if not path.is_file() or skip & set(rel.parts) or path.suffix == ".lock" or ".local." in path.name:
                continue
            with self.subTest(file=str(rel)):
                self.assertIsNone(private.search(path.read_text(errors="ignore")))

    def test_lockfiles_and_sidecars(self):
        self.mise("install", "--locked", "--dry-run", "npm:chrome-devtools-mcp")
        lock = tomllib.loads((self.repo / "mise.person.lock").read_text())
        bws = lock["tools"]["bitwarden-secrets-manager"][0]
        for key, value in bws.items():
            if key.startswith("platforms."):
                self.assertIn("/bws-v", value["url"])
                self.assertTrue(value["url"].endswith(".zip"))
        graph = next(self.repo.glob("locks/mise.agent-pod/**/aube-lock.yaml"))
        original = graph.read_text()
        graph.write_text(original + "\n# corrupted\n")
        result = self.mise("install", "--locked", "--dry-run", "npm:chrome-devtools-mcp", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("digest mismatch", result.stderr)
        graph.unlink()
        result = self.mise("install", "--locked", "--dry-run", "npm:chrome-devtools-mcp", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dependency sidecar", result.stderr)

    def doctor(self):
        result = self.mise("doctor", "project", "--json", ok=False)
        report = json.loads(result.stdout)
        self.assertFalse(report["errors"], report)
        return {item["name"]: item["status"] for item in report["checks"]}

    def test_doctor_rejects_invalid_inactive_config_and_wrong_symlink(self):
        self.mise("bootstrap", "dotfiles", "apply", "--yes")
        self.run_cmd("git", "-C", str(self.repo), "init", "-q")
        self.run_cmd("git", "-C", str(self.repo), "add", ".")
        checks = self.doctor()
        for check in ("wiring", "config-keys", "file-modes", "tasks"):
            self.assertEqual(checks[check], "pass", checks)
        bad = self.repo / "conf.d/bash/mise.inactive.toml"
        for content in ('[broken', '[settings]\nnot_a_mise_setting = true\n'):
            bad.write_text(content)
            self.assertEqual(self.doctor()["config-keys"], "fail")
        bad.unlink()
        other = self.home / "unrelated"
        other.mkdir()
        self.run_cmd("git", "-C", str(other), "init", "-q")
        link = self.home / ".config/mise"
        link.unlink()
        link.symlink_to(other)
        self.assertEqual(self.doctor()["wiring"], "fail")

    RESOLVER = "/etc/resolver/k8s-gateway"
    K8S_DNS = "conf.d/k8s-dns/mise.k8s-dns.toml"
    DNS_SECRETS = {"SECRET_DOMAIN": "example.test", "K8S_GATEWAY_IP": "10.1.1.1"}

    def sandbox_resolver(self):
        # The resolver is root-owned: point its entry into the sandbox, then
        # make sure no declared file is left that an apply would write for real.
        self.select("mac")
        out = self.home / "resolver"
        config = self.repo / self.K8S_DNS
        text = config.read_text()
        self.assertEqual(text.count(f'[bootstrap.files."{self.RESOLVER}"]'), 1)
        config.write_text(text.replace(f'[bootstrap.files."{self.RESOLVER}"]', f'[bootstrap.files."{out}"]')
                          .replace('owner = "root"\n', "").replace('group = "wheel"\n', ""))
        # This test applies only the resolver, not the other MacBook files.
        (self.repo / "conf.d/miroir-collector/mise.miroir-collector.toml").unlink()
        status = self.mise("bootstrap", "files", "status", "--json", env={**self.env, **self.DNS_SECRETS})
        self.assertEqual([entry["id"]["name"] for entry in json.loads(status.stdout)], [str(out)])
        return out

    def drop_resolver(self):
        # Drop the k8s-dns module, so an apply cannot write the real
        # /etc/resolver entry.
        (self.repo / self.K8S_DNS).unlink()
        self.assertNotIn(self.RESOLVER, self.mise("bootstrap", "files", "status", "--json").stdout)

    def test_k8s_dns_resolver_takes_zone_and_nameserver_from_secrets(self):
        # The zone is never committed: the file carries it as `domain`, and is
        # not named after it.
        config = tomllib.loads((ROOT / self.K8S_DNS).read_text())
        self.assertEqual(list(config["bootstrap"]["files"]), [self.RESOLVER])
        self.assertEqual(config["bootstrap"]["secrets"],
                         {"k8s_dns_zone": "SECRET_DOMAIN", "k8s_gateway_ip": "K8S_GATEWAY_IP"})
        out = self.sandbox_resolver()

        def apply(ok=True, **env):
            return self.mise("bootstrap", "files", "apply", "--yes", ok=ok,
                             env={**self.env, **self.DNS_SECRETS, **env})

        want = "domain example.test\nnameserver 10.1.1.1\n"
        apply()
        self.assertEqual(out.read_text(), want)
        # A missing secret aborts and leaves the file alone.
        for missing in self.DNS_SECRETS:
            with self.subTest(missing=missing):
                self.assertNotEqual(apply(ok=False, **{missing: ""}).returncode, 0)
                self.assertEqual(out.read_text(), want)

    def test_miroir_collector_config_requires_zone(self):
        self.select("mac")
        self.drop_resolver()
        out = self.home / ".config/miroir-collector/config.json"

        def apply(ok=True, **env):
            return self.mise("bootstrap", "files", "apply", "--yes", ok=ok,
                             env={**self.env, **env})

        status = self.mise("bootstrap", "files", "status", "--json",
                           env={**self.env, "SECRET_DOMAIN": "example.test"})
        self.assertEqual({entry["id"]["name"] for entry in json.loads(status.stdout)},
                         {str(out), str(out.parent)})
        missing = apply(ok=False)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("miroir_collector_zone", missing.stderr)
        self.assertFalse(out.parent.exists())
        apply(SECRET_DOMAIN="example.test")
        original = out.read_text()
        self.assertEqual(out.stat().st_mode & 0o777, 0o600)
        sources = json.loads(original)["sources"]
        self.assertTrue(sources)
        for source in sources:
            self.assertEqual(source["receive_url"],
                             f"https://miroir.example.test/api/connections/{source['id']}/receive")
        self.assertNotEqual(apply(ok=False, SECRET_DOMAIN="").returncode, 0)
        self.assertEqual(out.read_text(), original)

    def test_miroir_collector_schedule_and_fnox_handoff(self):
        self.select("mac")
        folder = self.repo / "conf.d/miroir-collector"
        fragment = folder / "mise.miroir-collector.toml"
        text = fragment.read_text()
        config = tomllib.loads(text)
        self.assertNotIn("miroir.example.test", text)
        self.assertEqual(config["bootstrap"]["secrets"], {"miroir_collector_zone": "SECRET_DOMAIN"})
        tool = "pipx:git+https://github.com/h-wb/miroir#subdirectory=collector"
        lock = tomllib.loads((self.repo / "mise.miroir-collector.lock").read_text())
        self.assertEqual(lock["tools"][tool][0]["version"], config["tools"][tool])
        schema = self.mise("config", "explain", "--file", str(fragment)).stdout
        self.assertNotIn("not a key mise reads", schema)
        self.assertEqual(tomllib.loads((folder / "fnox.toml").read_text()), {
            "providers": {"protonpass": {"type": "proton-pass", "vault": "Machines"}},
            "secrets": {
                f"MIROIR_TOKEN_{name.upper()}": {
                    "provider": "protonpass", "value": f"pass://Machines/miroir-collector/{name}",
                } for name in ("screen_macbook", "messages", "browser_macbook")
            },
        })
        agent = config["bootstrap"]["macos"]["launchd"]["agents"]["miroir-collector"]
        self.assertEqual(agent, {
            "program": "~/.local/bin/mise",
            "args": ["run", "--quiet", "miroir:collect"],
            "stdout_path": "~/Library/Logs/miroir-collector.log",
            "stderr_path": "~/Library/Logs/miroir-collector.log",
            "run_at_load": True,
            "start_interval": 3600,
        })
        self.fake("fnox", '''
test "$#" = 11 && test "$1 $2 $3 $4 $5" = '--if-missing error --non-interactive exec -c' &&
  test "$6" = "$HOME/.dotfiles/conf.d/miroir-collector/fnox.toml" &&
  test "$7" = -- && test "$8" = miroir-collector || exit 90
[ "$MISSING" != yes ] || exit 44
export MIROIR_TOKEN_SCREEN_MACBOOK=synthetic-secret-screen
export MIROIR_TOKEN_MESSAGES=synthetic-secret-messages
export MIROIR_TOKEN_BROWSER_MACBOOK=synthetic-secret-browser
shift 7
exec "$@"
''')
        self.fake("miroir-collector", '''
test "$#" = 3 && test "$1 $2" = 'run --config' &&
  test "$3" = "$HOME/.config/miroir-collector/config.json" || exit 91
test "$MIROIR_TOKEN_SCREEN_MACBOOK" = synthetic-secret-screen || exit 92
test "$MIROIR_TOKEN_MESSAGES" = synthetic-secret-messages || exit 93
test "$MIROIR_TOKEN_BROWSER_MACBOOK" = synthetic-secret-browser || exit 94
echo 'collector ran'
''')
        for missing, expected in (("no", 0), ("yes", 44)):
            with self.subTest(missing=missing):
                result = self.mise(*agent["args"][:2], "--skip-tools", agent["args"][2],
                                   ok=False, env={**self.env, "MISSING": missing})
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertEqual(result.stdout, "collector ran\n" if not expected else "")
                self.assertNotIn("synthetic-secret", result.stdout + result.stderr)

    def test_paseo_leaves_paseo_config_alone(self):
        # Only home-ops' overlay (paseo-overlay layer) merges into it.
        target = self.home / ".paseo/config.json"
        target.parent.mkdir()
        for content in ('{"version": 2, "theme": "dark"}', '{"unfinished":'):
            target.write_text(content)
            self.mise("bootstrap", "dotfiles", "apply", "--yes")
            self.assertEqual(target.read_text(), content)
        self.assertFalse((self.home / ".kube/main.yaml").exists())

    def apply_ai(self, **env):
        self.mise("bootstrap", "dotfiles", "apply", "--yes", env={**self.env, **env})

    def test_ai_paseo_general_renders_claude_and_opencode_mcp(self):
        # Keys present in the env must stay literal refs, never be rendered.
        self.apply_ai(MCP_API_KEY="secret-value", MEMINI_API_KEY="secret-value")
        target = self.home / ".claude/.claude.json"
        self.assertNotIn("secret-value", target.read_text())
        servers = json.loads(target.read_text())["mcpServers"]
        # In-cluster and keyless: the gateway's NetworkPolicy admits this pod.
        self.assertEqual(servers["toolhive"], {"type": "http", "url": "http://vmcp-mcp-general.llm.svc.cluster.local:4483/mcp"})
        self.assertEqual(servers["memini"]["url"],
                         "http://memini-general.llm.svc.cluster.local:8080/mcp")
        self.assertEqual(servers["memini"]["headers"],
                         {"Authorization": "Bearer ${MEMINI_API_KEY}"})
        self.assertEqual(servers["chrome-devtools"]["args"],
                         ["--browserUrl", "http://127.0.0.1:9222"])
        self.assertFalse((self.home / ".claude.json").exists())
        target = self.home / ".config/opencode/opencode.json"
        self.assertNotIn("secret-value", target.read_text())
        opencode = json.loads(target.read_text())
        self.assertEqual(set(opencode), {"$schema", "mcp", "plugins"})
        oc = opencode["mcp"]["servers"]
        self.assertEqual(oc["toolhive"], {"type": "remote", "url": "http://vmcp-mcp-general.llm.svc.cluster.local:4483/mcp"})
        self.assertEqual(set(oc), {"toolhive", "memini", "chrome-devtools"})
        self.assertEqual(opencode["plugins"][0]["options"]["base_url"],
                         "http://memini-general.llm.svc.cluster.local:8080")

    def test_ai_paseo_private_uses_the_private_gateway_and_memini(self):
        self.apply_ai(PASEO_DATA_SCOPE="private")
        servers = json.loads((self.home / ".claude/.claude.json").read_text())["mcpServers"]
        self.assertEqual(set(servers), {"toolhive", "memini", "chrome-devtools"})
        self.assertEqual(servers["toolhive"], {"type": "http", "url": "http://vmcp-mcp-private.llm.svc.cluster.local:4483/mcp"})
        self.assertEqual(servers["memini"]["url"],
                         "http://memini-private.llm.svc.cluster.local:8080/mcp")
        opencode = json.loads((self.home / ".config/opencode/opencode.json").read_text())
        self.assertEqual(set(opencode["mcp"]["servers"]),
                         {"toolhive", "memini", "chrome-devtools"})
        self.assertEqual(opencode["plugins"][0]["options"]["base_url"],
                         "http://memini-private.llm.svc.cluster.local:8080")

    def test_ai_paseo_private_reads_general_memory_when_the_pod_has_a_key(self):
        # home-ops gives the private pod a read-only key and the store's address.
        self.apply_ai(PASEO_DATA_SCOPE="private", MEMINI_GENERAL_API_KEY="secret-value",
                      MEMINI_GENERAL_URL="http://memini-general.llm.svc.cluster.local:8080")
        target = self.home / ".config/opencode/opencode.json"
        self.assertNotIn("secret-value", target.read_text())
        opencode = json.loads(target.read_text())["mcp"]["servers"]
        self.assertEqual(set(opencode), {"toolhive", "memini", "general_memory", "chrome-devtools"})
        self.assertEqual(opencode["general_memory"], {
            "type": "remote", "url": "http://memini-general.llm.svc.cluster.local:8080/mcp",
            "headers": {"Authorization": "Bearer {env:MEMINI_GENERAL_API_KEY}"}})
        self.assertEqual(opencode["memini"]["url"], "http://memini-private.llm.svc.cluster.local:8080/mcp")
        self.assertEqual(self.vibe_servers()["general_memory"], {
            "name": "general_memory", "transport": "streamable-http",
            "url": "http://memini-general.llm.svc.cluster.local:8080/mcp",
            "auth": {"type": "static", "api_key_env": "MEMINI_GENERAL_API_KEY"}})
        codex = tomllib.loads((self.home / ".codex/config.toml").read_text())["mcp_servers"]
        self.assertEqual(codex["general_memory"]["bearer_token_env_var"], "MEMINI_GENERAL_API_KEY")
        claude = json.loads((self.home / ".claude/.claude.json").read_text())["mcpServers"]
        self.assertEqual(claude["general_memory"]["headers"],
                         {"Authorization": "Bearer ${MEMINI_GENERAL_API_KEY}"})

    def vibe(self):
        return tomllib.loads((self.home / ".vibe/config.toml").read_text())

    def vibe_servers(self):
        return {v["name"]: v for v in self.vibe()["mcp_servers"]}

    def test_ai_claude_config_dir_is_the_same_everywhere(self):
        for machine in ("mac", "agent-pod"):
            with self.subTest(machine=machine):
                self.select(machine)
                out = json.loads(self.mise("env", "--json").stdout)
                self.assertEqual(f"{self.home}/.claude", out["CLAUDE_CONFIG_DIR"])

    def test_ai_paseo_urls_come_from_the_pod_env_when_set(self):
        # home-ops owns its service names; dotfiles only has the defaults.
        self.apply_ai(PASEO_DATA_SCOPE="private", TOOLHIVE_URL="http://gw.test/mcp",
                      MEMINI_BASE_URL="http://mem.test", CHROME_CDP_URL="http://127.0.0.1:1")
        servers = json.loads((self.home / ".claude/.claude.json").read_text())["mcpServers"]
        self.assertEqual("http://gw.test/mcp", servers["toolhive"]["url"])
        self.assertEqual("http://mem.test/mcp", servers["memini"]["url"])
        self.assertEqual(["--browserUrl", "http://127.0.0.1:1"], servers["chrome-devtools"]["args"])

    def test_ai_paseo_codex_and_vibe_follow_the_scope(self):
        self.apply_ai(PASEO_DATA_SCOPE="private")
        codex = tomllib.loads((self.home / ".codex/config.toml").read_text())["mcp_servers"]
        self.assertEqual(set(codex), {"toolhive", "memini", "chrome-devtools"})
        self.assertEqual(codex["toolhive"], {"url": "http://vmcp-mcp-private.llm.svc.cluster.local:4483/mcp"})
        self.assertEqual(set(self.vibe_servers()), {"toolhive", "memini", "chrome-devtools"})
        self.assertEqual(self.vibe_servers()["toolhive"]["startup_timeout_sec"], 300)
        self.apply_ai()
        general = self.vibe_servers()
        self.assertEqual(set(general), {"toolhive", "memini", "chrome-devtools"})
        self.assertEqual(general["toolhive"], {
            "name": "toolhive", "transport": "streamable-http", "url": "http://vmcp-mcp-general.llm.svc.cluster.local:4483/mcp",
            "startup_timeout_sec": 300})
        self.assertEqual(general["memini"]["url"],
                         "http://memini-general.llm.svc.cluster.local:8080/mcp")

    def test_ai_paseo_vibe_reaches_its_models_through_the_gateway(self):
        # Paseo runs Vibe over ACP (vibe-acp); a pod has no Mistral key, only the gateway's.
        self.apply_ai(LITELLM_API_KEY="secret-value")
        self.assertNotIn("secret-value", (self.home / ".vibe/config.toml").read_text())
        vibe = self.vibe()
        self.assertEqual(vibe["providers"], [{
            "name": "litellm", "api_base": "http://litellm.llm.svc.cluster.local:4000/v1",
            "api_key_env_var": "LITELLM_API_KEY", "backend": "generic"}])
        self.assertEqual({m["provider"] for m in vibe["models"]}, {"litellm"})
        self.assertIn(vibe["active_model"], {m["alias"] for m in vibe["models"]})
        self.apply_ai(LITELLM_BASE_URL="http://gw.test")
        self.assertEqual(self.vibe()["providers"][0]["api_base"], "http://gw.test/v1")

    SKILL_DIRS = (".agents/skills", ".claude/skills")
    CORE_SKILLS = {"board", "handbook", "tool-gateway"}
    WORKSHOP_SKILLS = {"orchestrate", "paseo-workspace-hygiene"}

    def test_declared_skills_have_catalogue_pins(self):
        for env, names in (("agents", self.CORE_SKILLS), ("agents-agent-pod", self.WORKSHOP_SKILLS)):
            with self.subTest(env=env):
                config = tomllib.loads((ROOT / module_file(env)).read_text())["skills"]
                lock = tomllib.loads((ROOT / f"mise.{env}.lock").read_text())
                self.assertEqual(set(config), names)
                self.assertEqual(set(lock["skills"]), names)
                self.assertEqual(lock["lockfile_version"], 6)
                for name, declaration in config.items():
                    self.assertEqual(declaration, {"source": "github:h-wb/skills", "ref": "main"})
                    pin, = lock["skills"][name]
                    self.assertEqual(pin["source"], declaration["source"])
                    self.assertEqual(pin["ref"], declaration["ref"])
                    self.assertEqual(pin["path"], f"skills/{name}")
                    self.assertRegex(pin["commit"], r"^[a-f0-9]{40}$")
                    self.assertRegex(pin["checksum"], r"^blake3:[a-f0-9]{64}$")

    def test_paseo_skills_reach_the_pods_only(self):
        for role in SETS:
            with self.subTest(role=role):
                self.select(role)
                missing = self.mise("skills", "ls", "--json").stderr
                skill_names = {line.split(" skill ", 1)[1].split()[0] for line in missing.splitlines()
                               if " skill " in line and " from github:h-wb/skills@" in line}
                expected = self.CORE_SKILLS | (self.WORKSHOP_SKILLS if role == "agent-pod" else set())
                self.assertEqual(skill_names, expected)

    def test_skill_sync_waits_for_the_fetch(self):
        self.fake("skill-mise", '''
case "$*" in
  *"skills ls --json")
    if [ "${SKILL_MISSING:-}" = 1 ]; then
      echo "mise WARN skill handbook from github:h-wb/skills@main is not installed: fetch failed" >&2
    fi ;;
  *"skills sync --global --prune") printf '%s\\n' "$MISE_SKILLS_DIR" >> "$HOME/synced" ;;
  *) exit 1 ;;
esac
''')
        unrelated = []
        for folder in self.SKILL_DIRS:
            directory = self.home / folder
            directory.mkdir(parents=True)
            custom = directory / "local-link"
            custom.symlink_to(self.home / "unrelated")
            unrelated.append(custom)
            (directory / "local-skill").mkdir()

        # The post-tools hook as mise renders it, run with the fake for mise_bin.
        self.select("agent-pod")
        hook = self.mise("bootstrap", "--dry-run", "--only", "tools").stdout.strip()
        self.assertTrue(hook.startswith("sh "), hook)
        self.assertEqual(hook.count(f"'{MISE}'"), 1)
        command = ("sh", "-c", hook.replace(f"'{MISE}'", f"'{self.bin / 'skill-mise'}'"))
        failed = self.run_cmd(*command, ok=False, env={**self.env, "SKILL_MISSING": "1"})
        self.assertNotEqual(failed.returncode, 0)
        self.assertFalse((self.home / "synced").exists())

        for _ in range(2):
            self.run_cmd(*command)
        self.assertTrue(all(link.is_symlink() for link in unrelated))
        self.assertTrue(all((self.home / folder / "local-skill").is_dir() for folder in self.SKILL_DIRS))
        self.assertEqual((self.home / "synced").read_text().splitlines(), list(self.SKILL_DIRS) * 2)

    def test_ai_person_configs_reference_the_key_by_name(self):
        # `person` without a class.
        (self.repo / "miserc.local.toml").write_text('env = ["agents", "agents-person"]\n')
        target = self.home / ".claude/.claude.json"
        target.parent.mkdir()
        before = {"oauthAccount": {"email": "x@y.z"},
                  "mcpServers": {"custom": {"type": "http", "url": "https://custom/mcp"}}}
        target.write_text(json.dumps(before))
        codex = self.home / ".codex/config.toml"
        codex.parent.mkdir()
        codex.write_text('model = "gpt-6"\n\n[mcp_servers.mine]\nurl = "https://mine/mcp"\n')
        vibe = self.home / ".vibe/config.toml"
        vibe.parent.mkdir()
        vibe.write_text('active_model = "devstral"\n\n[[mcp_servers]]\nname = "hand-added"\n'
                        'transport = "streamable-http"\nurl = "https://old/mcp"\n')
        self.apply_ai(MCP_API_KEY="secret-value", MEMINI_API_KEY="secret-value",
                      SECRET_DOMAIN="example.test")  # fnox supplies it during `apply`
        for path in (target, codex, vibe):
            self.assertNotIn("secret-value", path.read_text())
        after = json.loads(target.read_text())
        self.assertEqual(after["oauthAccount"], before["oauthAccount"])
        # Claude and Codex are general: mcp-general, plus memini-general directly.
        self.assertEqual(set(after["mcpServers"]), {"custom", "toolhive", "memini"})
        self.assertEqual(after["mcpServers"]["toolhive"], {
            "type": "http", "url": "https://mcp-general.example.test/mcp",
            "headers": {"x-api-key": "${MCP_API_KEY}"}})
        self.assertEqual(after["mcpServers"]["memini"], {
            "type": "http", "url": "https://memini-general.example.test/mcp",
            "headers": {"Authorization": "Bearer ${MEMINI_API_KEY}"}})
        codex = tomllib.loads(codex.read_text())
        self.assertEqual(codex["model"], "gpt-6")
        self.assertEqual(set(codex["mcp_servers"]), {"mine", "toolhive", "memini"})
        self.assertEqual(codex["mcp_servers"]["memini"]["bearer_token_env_var"], "MEMINI_API_KEY")
        # Vibe is private: mcp-private and memini-private. Its own keys survive;
        # its server array is ours, whole.
        self.assertEqual(self.vibe()["active_model"], "devstral")
        self.assertNotIn("providers", self.vibe())  # the gateway provider is the pods' only
        servers = self.vibe_servers()
        self.assertEqual(set(servers), {"toolhive", "memini"})
        self.assertEqual(servers["memini"]["url"], "https://memini-private.example.test/mcp")
        self.assertEqual(servers["memini"]["auth"], {"type": "static", "api_key_env": "MEMINI_API_KEY"})
        self.assertEqual(servers["toolhive"]["url"], "https://mcp-private.example.test/mcp")
        self.assertEqual(servers["toolhive"]["startup_timeout_sec"], 300)
        self.assertEqual(servers["toolhive"]["auth"], {
            "type": "static", "api_key_env": "MCP_API_KEY",
            "api_key_header": "x-api-key", "api_key_format": "{token}"})
        self.assertFalse((self.home / ".claude.json").exists())

    def test_tn1_ssh_uses_proton_pass_agent_with_the_macos_module(self):
        # IdentityAgent follows the macos module (every Mac), not the OS.
        for role, agent in (("mac", True), ("desktop-pod", False)):
            with self.subTest(role=role):
                self.select(role)
                target = self.home / ".ssh/config"
                self.mise("bootstrap", "dotfiles", "apply", "--yes", "--force", str(target), env={
                    **self.env, "SSH_TRUENAS_HOST": "tn.example", "SSH_TRUENAS_USER": "someone",
                })
                env = {**self.env, "SSH_AUTH_SOCK": str(self.home / "other-agent.sock")}
                result = self.run_cmd("ssh", "-G", "-F", str(target), "TN1", env=env)
                config = dict(line.split(" ", 1) for line in result.stdout.splitlines())
                self.assertEqual(config["hostname"], "tn.example")
                self.assertEqual(config["user"], "someone")
                if agent:
                    self.assertEqual(os.path.expanduser(config["identityagent"]),
                                     str(Path.home() / ".ssh/proton-pass-agent.sock"))
                else:
                    self.assertNotIn("identityagent", config)

    def test_macos_doctor_checks_proton_pass_ssh_agent(self):
        check = "proton-pass-ssh-agent"
        self.assertNotIn(check, self.doctor())
        self.fake("ssh-add", '''
[ "$SSH_AUTH_SOCK" = "$HOME/.ssh/proton-pass-agent.sock" ] || exit 2
[ "$1" = "-l" ] || exit 2
echo example-key-fingerprint
echo example-agent-message >&2
exit "$TEST_SSH_ADD_EXIT"
''')
        for status, expected in ((0, "pass"), (1, "fail"), (2, "fail")):
            with self.subTest(status=status):
                result = self.mise("-E", "mac", "doctor", "project", "--json", ok=False, env={
                    **self.env, "SSH_AUTH_SOCK": str(self.home / "other-agent.sock"),
                    "TEST_SSH_ADD_EXIT": str(status),
                })
                report = json.loads(result.stdout)
                self.assertFalse(report["errors"], report)
                checks = {item["name"]: item["status"] for item in report["checks"]}
                self.assertEqual(checks[check], expected)
                self.assertNotIn("example-key-fingerprint", result.stdout + result.stderr)
                self.assertNotIn("example-agent-message", result.stdout + result.stderr)

    def test_person_opencode_litellm_profile(self):
        (self.repo / "miserc.local.toml").write_text('env = ["agents", "agents-person"]\n')
        profile = self.home / ".config/opencode/opencode.json"
        profile.parent.mkdir(parents=True)
        existing = {"providers": {"anthropic": {"settings": {"timeout": 60000}}}}
        profile.write_text(json.dumps(existing))
        self.apply_ai()
        self.assertEqual(json.loads(profile.read_text()), existing)

        self.apply_ai(SECRET_DOMAIN="example.test", LITELLM_API_KEY="test-only")
        self.apply_ai()  # Preserve the last endpoint when rendering without fnox.
        self.assertNotIn("test-only", profile.read_text())
        self.assertEqual(json.loads(profile.read_text())["providers"], {
            **existing["providers"],
            "openai": {"settings": {
                "baseURL": "https://litellm.example.test/v1",
                "apiKey": "{env:LITELLM_API_KEY}",
            }},
        })

    def test_ai_person_without_a_domain_leaves_servers_out(self):
        # The domain is never committed: fnox supplies SECRET_DOMAIN from Proton
        # Pass during `apply`. Any render without it leaves the gateway and memini
        # servers out, and the merge keeps what the last apply wrote.
        self.assertIn("SECRET_DOMAIN", tomllib.loads((self.repo / "fnox.toml").read_text())["secrets"])
        (self.repo / "miserc.local.toml").write_text('env = ["agents", "agents-person"]\n')
        self.apply_ai()
        self.assertEqual({}, json.loads((self.home / ".claude/.claude.json").read_text()).get("mcpServers", {}))
        for path in (".codex/config.toml", ".vibe/config.toml"):
            target = self.home / path
            self.assertNotIn("mcp_servers", tomllib.loads(target.read_text()) if target.exists() else {})
        self.apply_ai(SECRET_DOMAIN="example.test")
        servers = {"toolhive", "memini"}
        self.assertEqual(servers, set(json.loads((self.home / ".claude/.claude.json").read_text())["mcpServers"]))
        self.apply_ai()
        self.assertEqual(servers, set(json.loads((self.home / ".claude/.claude.json").read_text())["mcpServers"]))
        self.assertEqual({"toolhive", "memini"}, set(self.vibe_servers()))

    def test_ai_wrappers_run_agents_under_the_ai_fnox_config(self):
        # Each wrapper's fnox profile is its agent's scope var.
        expected = {"conf.d/agents/mise.agents-person.toml": {"claude": "claude", "codex": "codex", "vibe": "vibe"}}
        opencode = None
        for path, agents in expected.items():
            wrappers = tomllib.loads((self.repo / path).read_text())["wrappers"]
            if path.endswith("mise.agents-person.toml"):
                opencode = wrappers.pop("opencode")
            self.assertEqual(set(wrappers), set(agents))
            for name, wrapper in wrappers.items():
                with self.subTest(wrapper=name):
                    self.assertEqual(wrapper["command"], "fnox")
                    self.assertEqual(wrapper["args"], [
                        "-c", "{{ mise_config_dir }}/conf.d/agents/fnox.toml",
                        "-P", "{{ vars.%s_scope }}" % agents[name],
                        "--if-missing", "warn", "--non-interactive", "exec", "--", name])
        self.assertEqual(opencode, {"command": "fnox", "args": [
            "-c", "{{ mise_config_dir }}/conf.d/agents/fnox.toml", "-P", "opencode",
            "--no-defaults", "--if-missing", "error", "--non-interactive", "exec", "--", "opencode",
        ]})
        # Pods take the key from their env: no wrapper outside workstations.
        self.assertNotIn("wrappers", (self.repo / "conf.d/agents/mise.agents-agent-pod.toml").read_text())

    def test_ai_fnox_config_holds_only_the_agents_secrets(self):
        agents = tomllib.loads((self.repo / "conf.d/agents/fnox.toml").read_text())
        self.assertNotIn("secrets", agents)  # only named profiles
        self.assertEqual(set(agents["providers"]), {"k8s", "protonpass"})
        # The scopes' keys are read from the cluster, with the KUBECONFIG person sets
        # (a wrapper gets the global [env]), as in every repo: no kubeconfig here.
        self.assertEqual(agents["providers"]["k8s"], {"type": "kubernetes", "namespace": "llm"})
        person = tomllib.loads((self.repo / "conf.d/person/mise.person.toml").read_text())
        self.assertIn("KUBECONFIG", person["env"])
        for scope in ("general", "private"):
            for key in ("MCP_API_KEY", "MEMINI_API_KEY"):
                self.assertEqual(agents["profiles"][scope]["secrets"][key]["provider"], "k8s")
        profiles = {name: {k for k, v in p["secrets"].items() if v.get("env", True)}
                    for name, p in agents["profiles"].items()}
        self.assertEqual(profiles, {"general": {"MCP_API_KEY", "MEMINI_API_KEY"},
                                    "private": {"MCP_API_KEY", "MEMINI_API_KEY"},
                                    "opencode": {"LITELLM_API_KEY"}})
        self.assertEqual(agents["profiles"]["opencode"]["secrets"]["LITELLM_API_KEY"], {
            "provider": "protonpass", "value": "pass://Machines/litellm-workstation/password",
        })
        # A variable one scope holds is stripped from the others, never inherited.
        names = set().union(*profiles.values())
        for name, p in agents["profiles"].items():
            self.assertEqual(set(p["secrets"]), names, name)
        # Every scope an agent defaults to has a profile to run under.
        scopes = {v for k, v in tomllib.loads(
            (self.repo / "conf.d/agents/mise.agents.toml").read_text())["vars"].items() if k.endswith("_scope")}
        self.assertEqual(scopes, set(profiles) - {"opencode"})
        repo = tomllib.loads((self.repo / "fnox.toml").read_text())
        self.assertNotIn("MCP_API_KEY", repo["secrets"])
        self.assertNotIn("profiles", repo)

    def mock_proton(self):
        self.fake("uname", 'echo "${TEST_OS:-Linux}"')
        self.fake("security", '''
printf '%s\\n' "$*" >> "$HOME/keychain.calls"
[ -n "${TEST_KEYCHAIN_TOKEN:-}" ] || exit 1
printf '%s' "$TEST_KEYCHAIN_TOKEN"
''')
        self.fake("pass-cli", '''
printf '%s:%s\\n' "${PROTON_PASS_SESSION_DIR##*/}" "$*" >> "$HOME/pass.calls"
case "$1" in
info) [ -f "$PROTON_PASS_SESSION_DIR/authenticated" ] && [ "${TEST_SESSION_EXPIRED:-0}" != 1 ] ;;
logout)
    [ "${TEST_LOGOUT_FAIL:-0}" != 1 ] || exit 1
    rm -f "$PROTON_PASS_SESSION_DIR/authenticated" ;;
login)
    mkdir -p "$PROTON_PASS_SESSION_DIR"
    # Simulate a partial cache even when the login is rejected.
    printf '%s' "$PROTON_PASS_PERSONAL_ACCESS_TOKEN" > "$PROTON_PASS_SESSION_DIR/authenticated"
    [ "${TEST_LOGIN_FAIL:-0}" != 1 ] ;;
esac
''')

    def proton_login(self, session="home-ops", **env):
        return self.mise("run", "--skip-tools", "proton:login", session,
                         ok=False, env={**self.env, **env})

    def test_proton_login_rotates_reuses_and_refreshes_only_its_session(self):
        self.mock_proton()
        session = self.home / ".local/state/pass-cli/home-ops"
        other = self.home / ".local/state/pass-cli/obsidian-workspace/authenticated"
        other.parent.mkdir(parents=True)
        other.write_text("other-session")
        for token, expired, expected_logins in (("first", "0", 1), ("first", "0", 1),
                                                ("second", "0", 2), ("second", "1", 3)):
            with self.subTest(token=token, expired=expired):
                result = self.proton_login(PROTON_PASS_TOKEN=token, TEST_SESSION_EXPIRED=expired)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((session / "authenticated").read_text(), token)
                self.assertEqual((self.home / "pass.calls").read_text().count("home-ops:login\n"), expected_logins)
                self.assertEqual(other.read_text(), "other-session")
                self.assertEqual(session.stat().st_mode & 0o777, 0o700)
                self.assertEqual((session / ".token-fingerprint").stat().st_mode & 0o777, 0o600)

    def test_proton_login_clears_cached_access_when_token_removed_or_rejected(self):
        self.mock_proton()
        session = self.home / ".local/state/pass-cli/home-ops"
        for failure in ({"PROTON_PASS_TOKEN": "", "TEST_LOGOUT_FAIL": "1"},
                        {"PROTON_PASS_TOKEN": "rejected-dummy-token", "TEST_LOGIN_FAIL": "1"}):
            with self.subTest(failure=failure):
                result = self.proton_login(PROTON_PASS_TOKEN="old-dummy-token")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                result = self.proton_login(**failure)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(session.exists())
                for token in ("old-dummy-token", "rejected-dummy-token"):
                    self.assertNotIn(token, result.stdout + result.stderr)
                    self.assertNotIn(token, (self.home / "pass.calls").read_text())

    def test_proton_login_uses_macos_keychain_and_does_not_fall_back(self):
        self.mock_proton()
        env = {"TEST_OS": "Darwin", "USER": "fixture-user", "PROTON_PASS_TOKEN": "unrelated-dummy-token"}
        result = self.proton_login(TEST_KEYCHAIN_TOKEN="keychain-first", **env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        session = self.home / ".local/state/pass-cli/home-ops"
        self.assertEqual((session / "authenticated").read_text(), "keychain-first")
        self.assertIn("-s pass-cli-home-ops -a fixture-user -w", (self.home / "keychain.calls").read_text())
        result = self.proton_login(TEST_KEYCHAIN_TOKEN="keychain-second", **env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((session / "authenticated").read_text(), "keychain-second")
        result = self.proton_login(**env)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(session.exists())

    REPO_LOGIN = """
[env]
PROTON_PASS_SESSION_DIR = "{{env.HOME}}/.local/state/pass-cli/{{ vars.pass_session | default(value='obsidian-workspace') }}"
[tasks."pass:login"]
depends = [{ task = "proton:login", args = ["{{ vars.pass_session | default(value='obsidian-workspace') }}"], optional = true }]
"""

    def test_repo_login_uses_the_machines_session_or_its_own(self):
        self.mock_proton()
        project = self.home / "project"
        project.mkdir()
        state = self.home / ".local/state/pass-cli"
        for machine, session in (("pc", "obsidian-workspace"), ("agent-pod", "paseo-general")):
            for monorepo in (False, True):
                with self.subTest(machine=machine, monorepo=monorepo):
                    self.select(machine)
                    shutil.rmtree(state, ignore_errors=True)
                    (project / "mise.toml").write_text(
                        ("monorepo_root = true\n" if monorepo else "") + self.REPO_LOGIN)
                    env = {**self.env, "PROTON_PASS_TOKEN": "repo-dummy-token"}
                    result = self.mise("-C", str(project), "run", "--skip-tools", "pass:login",
                                       ok=False, env=env)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual([p.name for p in state.iterdir()], [session])
                    self.assertEqual((state / session / "authenticated").read_text(), "repo-dummy-token")
                    out = json.loads(self.mise("-C", str(project), "env", "--json", env=env).stdout)
                    self.assertEqual(out["PROTON_PASS_SESSION_DIR"], str(state / session))

    def test_a_repo_that_logs_in_loads_without_dotfiles(self):
        self.mock_proton()
        project = self.home / "project"
        project.mkdir()
        (project / "mise.toml").write_text(self.REPO_LOGIN + '[tasks.hello]\nrun = "echo hello"\n')
        empty = self.home / "no-dotfiles"
        empty.mkdir()
        env = {**self.env, "MISE_CONFIG_DIR": str(empty)}
        self.assertIn("pass:login", self.mise("-C", str(project), "tasks", "ls", env=env).stdout)
        for task in ("hello", "pass:login"):
            self.mise("-C", str(project), "run", "--skip-tools", task, env=env)
        self.assertFalse((self.home / "pass.calls").exists())

    def test_paseo_login_and_session_dir_share_the_scope_name(self):
        # The pod's bootstrap logs in to the session its tools then read.
        self.mock_proton()
        for scope in ("general", "private"):
            with self.subTest(scope=scope):
                env = {**self.env, "PASEO_DATA_SCOPE": scope, "PROTON_PASS_TOKEN": "dummy-token"}
                result = self.mise("run", "--skip-tools", "agent-pod:pass-login", ok=False, env=env)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                session = self.home / f".local/state/pass-cli/paseo-{scope}"
                self.assertEqual((session / "authenticated").read_text(), "dummy-token")
                out = json.loads(self.mise("env", "--json", env=env).stdout)
                self.assertEqual(out["PROTON_PASS_SESSION_DIR"], str(session))
                self.assertEqual(out["PROTON_PASS_AGENT_REASON"], f"paseo-{scope} fnox")

    def test_proton_login_holds_one_lock_per_machine(self):
        # Two agents logging in at once would clear and rebuild a session under
        # each other. The template's lock reaches every task that extends it.
        project = self.home / "project"
        project.mkdir()
        (project / "mise.toml").write_text(self.REPO_LOGIN)
        self.assertEqual(json.loads(self.mise("tasks", "info", "--json", "proton:login").stdout)["lock"],
                         ["proton-pass-login"])
        deps = self.mise("-C", str(project), "tasks", "deps", "pass:login").stdout
        self.assertIn("proton:login", deps)

    def test_proton_login_rejects_session_paths_before_mutation(self):
        self.mock_proton()
        result = self.proton_login("../outside", PROTON_PASS_TOKEN="dummy-token")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.home / "pass.calls").exists())

    def test_proton_login_finishes_before_task_secrets_are_resolved(self):
        self.mock_proton()
        self.fake("fnox", '''
if [ "$1" = --version ]; then echo 'fnox 1.42.1'; exit 0; fi
case "$*" in
*--describe*)
    printf '%s\\n' '{"schema":1,"fnox_version":"1.42.1","profile":["default"],"keys":[{"key":"FIXTURE_SECRET","kind":"secret","env":"exec","injectable":{"exec":true,"shell":false}}],"dynamic_leases":[]}' ;;
*)
    [ -f "$PROTON_PASS_SESSION_DIR/authenticated" ] || exit 1
    printf '%s\\n' resolved >> "$HOME/fnox.calls"
    printf '%s\\n' '{"schema":1,"fnox_version":"1.42.1","scope":"exec","profile":["default"],"set":{"FIXTURE_SECRET":"dummy-secret"},"files":{},"remove":[],"missing":[],"leases":[]}' ;;
esac
''')
        project = self.home / "secret-project"
        project.mkdir()
        (project / "mise.toml").write_text('''
[settings]
experimental = true
[secrets.fnox]
''' + self.REPO_LOGIN + '''
[tasks.consume]
depends = ["pass:login"]
secrets = ["FIXTURE_SECRET"]
run = 'test -n "$FIXTURE_SECRET" && touch "$HOME/consumed"'
''')
        (project / "fnox.toml").write_text('[secrets.FIXTURE_SECRET]\nvalue = "unused"\n')
        args = ("-C", str(project), "run", "--skip-tools", "consume")
        result = self.mise(*args, ok=False, env={**self.env, "PROTON_PASS_TOKEN": "dummy-token"})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.home / "consumed").exists())
        calls = (self.home / "fnox.calls").read_text()
        (self.home / "consumed").unlink()
        result = self.mise(*args, ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.home / "consumed").exists())
        self.assertEqual(calls, (self.home / "fnox.calls").read_text())

    def test_repo_checkouts_receive_no_host_copies(self):
        (self.home / "Repositories/miroir").mkdir(parents=True)
        (self.home / "Repositories/sento").mkdir(parents=True)
        self.mise("bootstrap", "dotfiles", "apply", "--yes")
        for path in ("Repositories/miroir/mise.local.toml",
                     "Repositories/sento/mise.local.toml",
                     "Repositories/sento/fnox.toml"):
            self.assertFalse((self.home / path).exists(), path)

    def test_paseo_overlay_layer_loads_only_when_declared(self):
        # The scope overlay (/etc/paseo/config/paseo.json, mounted by home-ops
        # pods) is merged into ~/.paseo/config.json by the `paseo-overlay`
        # layer, which the pods declare after their set. Undeclared — tests,
        # workstations — the entry must not load, so bootstrap never looks for
        # /etc/paseo. The pods' args are asserted in home-ops' tests/test_paseo.py.
        self.select("agent-pod")
        self.assertNotIn("paseo-overlay", self.mise("config").stdout)
        (self.repo / "miserc.local.toml").write_text(
            'env = ["agent-pod", "paseo-overlay"]\n')
        self.assertIn("conf.d/paseo-overlay/mise.paseo-overlay.toml", self.mise("config").stdout)

    def test_desktop_apps_run_their_shim_without_a_wrapper(self):
        # anki-session and obsidian-session only set env and waited for
        # libraries: a shim applies [env], and supervisord's anki.conf only
        # exists once the bootstrap installed the libraries.
        self.select("desktop-pod")
        self.mise("bootstrap", "dotfiles", "apply", "--yes")
        apps = self.home / ".local/share/applications"
        for app, shim in (("anki", "anki"), ("obsidian", "obsidian")):
            with self.subTest(app=app):
                exec_line = next(line for line in (apps / f"{app}.desktop").read_text().splitlines()
                                 if line.startswith("Exec="))
                self.assertIn(f"{self.home}/.local/share/mise/shims/{shim}", exec_line)
                self.assertFalse((self.home / f".local/bin/{app}-session").exists())
        anki = tomllib.loads((ROOT / "conf.d/anki/mise.anki-desktop-pod.toml").read_text())
        conf = anki["bootstrap"]["files"]["/etc/neko/supervisord/anki.conf"]["content"]
        self.assertIn("command=/home/%(ENV_USER)s/.local/share/mise/shims/anki\n", conf)
        self.assertEqual(anki["env"]["QTWEBENGINE_DISABLE_SANDBOX"], "1")
        env = self.mise("env", "--shell", "bash").stdout
        self.assertIn("QTWEBENGINE_DISABLE_SANDBOX=1", env)
        self.assertIn("LANG=C.UTF-8", env)

    def test_a_module_unapplies_alone(self):
        # `mise bootstrap unapply` plans from the config with and without the
        # named envs: a module and its combination remove their own files,
        # never the role's or another module's.
        self.select("desktop-pod")
        self.mise("bootstrap", "dotfiles", "apply", "--yes")
        mine = [self.home / ".local/share/applications/anki.desktop"]
        others = [self.home / ".local/share/applications/obsidian.desktop",
                  self.home / ".local/share/applications/code.desktop"]
        for path in mine + others:
            self.assertTrue(path.is_symlink() or path.exists(), path)
        plan = self.mise("bootstrap", "unapply", "anki", "anki-desktop-pod", "--dry-run").stdout
        for path in mine:
            self.assertIn(path.name, plan)
        for path in others:
            self.assertNotIn(path.name, plan)
        self.mise("bootstrap", "unapply", "anki", "anki-desktop-pod", "--yes")
        for path in mine:
            self.assertFalse(path.is_symlink() or path.exists(), path)
        for path in others:
            self.assertTrue(path.is_symlink() or path.exists(), path)

    def test_a_role_needs_none_of_its_modules(self):
        # A role's tasks never name a module's: each role alone validates, and a
        # module with setup runs it from its own final hook.
        for role in SETS:
            with self.subTest(role=role):
                (self.repo / "miserc.local.toml").write_text("env = " + json.dumps(declared(role)) + "\n")
                self.mise("tasks", "validate", "--errors-only")
        for module in sorted(MODULES | set(COMBINATIONS)):
            config = tomllib.loads((ROOT / module_file(module)).read_text())
            hook = config.get("bootstrap", {}).get("hooks", {}).get("final")
            if hook is None or " run " not in hook["run"]:
                continue  # a hook that runs its command itself (anki's supervisorctl)
            with self.subTest(module=module):
                # A second mise must not install the role's tools first: that
                # OOM-killed neko's fetch init container on a fresh volume.
                self.assertIn(" run --skip-tools ", hook["run"])
                task = hook["run"].split()[-1].strip("'\"")
                self.assertIn(task, config.get("tasks", {}))
        self.select("desktop-pod")
        hooks = self.mise("bootstrap", "--dry-run", "--only", "final-hook").stdout
        self.assertIn("run --skip-tools kde-desktop-pod:settings", hooks)
        self.assertIn("supervisorctl -c /etc/neko/supervisord.conf update anki", hooks)

    def test_no_declared_environment_loads_the_base_only(self):
        # Nothing is detected: a machine that declares nothing gets config.toml
        # alone, whatever its platform or paths, and the doctor says why.
        (self.repo / "miserc.local.toml").unlink()
        configs = [line.split()[0] for line in self.mise("config").stdout.splitlines()]
        self.assertEqual(configs, ["~/.dotfiles/config.toml"])
        self.assertNotIn("is exists", (self.repo / "miserc.toml").read_text())
        self.mise("bootstrap", "dotfiles", "apply", "--yes")
        report = self.mise("doctor", "project", "--json", ok=False).stdout
        wiring = next(c for c in json.loads(report)["checks"] if c["name"] == "wiring")
        self.assertEqual(wiring["status"], "fail")
        self.assertIn("DOTFILES_ENV", wiring["hint"])

    def test_save_env_declares_a_set_and_extra_layers(self):
        # What install.sh and home-ops rely on: mise writes the declaration
        # itself, before it applies anything, so a failed run still leaves it.
        local = self.repo / "miserc.local.toml"
        local.unlink()
        (self.repo / "config.local.toml").write_text(
            '[bootstrap.repos]\n"~/nowhere" = { url = "file:///does/not/exist.git" }\n')
        result = self.mise("bootstrap", "--save-env", "--yes", "--only", "repos", ok=False,
                           env={**self.env, "MISE_ENV": "agent-pod,paseo-overlay"})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(tomllib.loads(local.read_text()), {"env": ["agent-pod", "paseo-overlay"]})
        configs = self.mise("config").stdout
        self.assertIn("config.agent-pod.toml", configs)
        self.assertIn("conf.d/paseo-overlay/mise.paseo-overlay.toml", configs)

    URL = "https://github.com/h-wb/dotfiles.git"

    def install(self, ok=True, **extra):
        (self.home / "mise.calls").unlink(missing_ok=True)
        result = self.run_cmd("sh", str(self.repo / "install.sh"), ok=ok, env={**self.env, **extra})
        calls = self.home / "mise.calls"
        return result, calls.read_text().splitlines() if calls.exists() else []

    def test_installer_runs_the_two_steps(self):
        # The checkout with the declaration, then apply: what home-ops runs on the pods.
        self.fake_mise()
        (self.repo / "miserc.local.toml").unlink()
        for machine in ("mac", "pc", "pc,extra"):
            with self.subTest(machine=machine):
                _, calls = self.install(DOTFILES_ENV=machine, MISE_ENV="inherited")
                # The declared environment, never an activated shell's.
                self.assertEqual(calls, [
                    f"-E {machine} bootstrap --from {self.URL} --from-dir {self.repo} --config-dir . "
                    "--save-env --yes --only final-hook",
                    "run apply"])

    def test_installer_reuses_a_clone_and_its_declaration(self):
        # mise reuses a checkout only when --from is its origin, SSH or not. An
        # existing clone is never pulled: no ref, no --update.
        self.fake_mise()
        self.fake("git", 'echo "git@github.com:h-wb/dotfiles.git"')
        (self.repo / ".git").mkdir()
        _, calls = self.install(MISE_ENV="inherited")
        self.assertEqual(calls, [
            f"bootstrap --from git@github.com:h-wb/dotfiles.git --from-dir {self.repo} --config-dir . "
            "--yes --only final-hook",
            "run apply"])

    def test_installer_needs_an_environment_once_and_a_real_set(self):
        self.fake_mise()
        (self.repo / "miserc.local.toml").unlink()
        result, calls = self.install(ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DOTFILES_ENV", result.stderr)
        self.assertEqual(calls, [])
        for bad in ('bogus"', "paseo,", ",paseo-overlay", "a,,b"):
            with self.subTest(env=bad):
                result, calls = self.install(ok=False, DOTFILES_ENV=bad)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [])
        # A well-formed name that is no set: the checkout is there, apply never runs.
        result, calls = self.install(ok=False, DOTFILES_ENV="bogus")
        self.assertIn("not a set", result.stderr)
        self.assertEqual(len(calls), 1)

    def test_installer_installs_mise_only_when_missing(self):
        (self.bin / "mise").unlink()
        self.fake("curl", '''
while [ "$1" != -o ]; do shift; done
printf 'touch "$HOME/partial-ran"\\n' > "$2"
exit 22
''')
        result, _ = self.install(ok=False, DOTFILES_ENV="mac")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.home / "partial-ran").exists())
        # A downloaded installer runs and puts mise where install.sh looks.
        self.fake("curl", '''
while [ "$1" != -o ]; do shift; done
printf '%s\\n' 'cp "$HOME/fake-mise" "$HOME/.local/bin/mise"' > "$2"
''')
        self.fake_mise()
        (self.bin / "mise").rename(self.home / "fake-mise")
        _, calls = self.install(DOTFILES_ENV="mac")
        self.assertEqual(calls[-1], "run apply")

    def apply(self, *args, ok=False, **extra):
        for name in ("mise.calls", "fnox.calls", "pass-cli.calls"):
            (self.home / name).unlink(missing_ok=True)
        (self.home / "mise.calls").touch()
        status = self.home / ".local/state/dotfiles.status"
        status.unlink(missing_ok=True)
        result = self.run_cmd("sh", "-c", 'cd "$HOME/.dotfiles" && exec sh scripts/apply "$@"', "apply", *args,
                              ok=ok, env={**self.env, **extra})
        calls = (self.home / "mise.calls").read_text()
        return result, status.read_text().split()[:2] if status.exists() else None, calls

    FORCE = " --force-dotfiles" if sys.platform.startswith("linux") else ""

    def test_apply_modes(self):
        self.fake_mise()
        self.fake("fnox", 'printf "%s\\n" "$*" >> "$HOME/fnox.calls"\n'
                  'while [ "$1" != -- ]; do shift; done; shift; exec "$@"')
        kube = self.home / ".kube"
        kube.mkdir()
        unattended = f"bootstrap --yes --skip-dirty --locked{self.FORCE}\n"

        with self.subTest("a person without a session stops at the preflight"):
            result, status, calls = self.apply()
            self.assertEqual(result.returncode, 1)
            self.assertEqual(status, ["error", "none"])
            self.assertNotIn("bootstrap", calls)

        with self.subTest("fresh volume, no token"):
            result, status, calls = self.apply("--unattended")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(status, ["degraded", "fresh"])
            self.assertIn(unattended, calls)
            self.assertFalse((self.home / "fnox.calls").exists())

        self.fake("pass-cli", 'printf "%s\\n" "$*" >> "$HOME/pass-cli.calls"; exit 1')
        with self.subTest("fresh volume, token rejected"):
            _, status, calls = self.apply("--unattended", PROTON_PASS_TOKEN="fixture-pat")
            self.assertEqual(status, ["degraded", "fresh"])
            self.assertEqual(calls.count("bootstrap --yes"), 1)
            self.assertIn("login --pat", (self.home / "pass-cli.calls").read_text())

        self.fake("pass-cli", '[ "$1" = login ] && [ "$2" = --pat ]')
        with self.subTest("the pod's token logs in: secrets, once"):
            result, status, calls = self.apply("--unattended", ok=True, PROTON_PASS_TOKEN="fixture-pat")
            self.assertEqual(status, ["ok", "secrets"])
            self.assertEqual(calls.count("bootstrap --yes"), 1)
            self.assertIn(unattended, calls)
            self.assertIn("--if-missing error exec -c fnox.toml -- mise bootstrap",
                          (self.home / "fnox.calls").read_text())

        (kube / "main.yaml").write_text("fixture credentials\n")
        self.fake("pass-cli", 'printf "%s\\n" "$*" >> "$HOME/pass-cli.calls"; exit 1')
        with self.subTest("secrets on disk, token rejected"):
            _, status, calls = self.apply("--unattended", PROTON_PASS_TOKEN="fixture-pat")
            self.assertEqual(status, ["degraded", "protect"])
            self.assertIn("bootstrap --yes --skip-dirty --locked --skip dotfiles\n", calls)
            self.assertFalse((self.home / "fnox.calls").exists())

        with self.subTest("bootstrap fails"):
            _, status, _ = self.apply("--unattended", TEST_BOOTSTRAP_EXIT="3")
            self.assertEqual(status, ["error", "protect"])

        with self.subTest("the apply is stopped (a timeout, OOM)"):
            _, status, _ = self.apply("--unattended", TEST_BOOTSTRAP_KILL="1")
            self.assertEqual(status, ["running", "protect"])

    def test_apply_for_a_person(self):
        self.fake_mise()
        self.fake("pass-cli", "exit 0")
        self.fake("fnox", 'while [ "$1" != -- ]; do shift; done; shift; exec "$@"')
        _, status, calls = self.apply(ok=True)
        self.assertEqual(status, ["ok", "secrets"])
        self.assertEqual(calls, f"bootstrap --yes{self.FORCE}\n")
        _, status, calls = self.apply("--dry-run", ok=True)
        self.assertEqual(calls, f"bootstrap --dry-run{self.FORCE}\n")
        self.assertIsNone(status)  # a dry run reports nothing
        for flag in ("--pull", "--upgrade"):
            with self.subTest(flag=flag):
                result, status, calls = self.apply(flag)
                self.assertEqual(result.returncode, 2)
                self.assertIsNone(status)
                self.assertEqual(calls, "")

    def test_apply_task_passes_its_flags(self):
        self.select("editor-pod")
        (self.repo / "scripts/apply").write_text('echo "$*" > "$HOME/apply.args"; pwd >> "$HOME/apply.args"\n')
        # Offline here: a real `mise run` installs the machine's tools first.
        env = {**self.env, "MISE_TASK_RUN_AUTO_INSTALL": "false"}
        self.mise("run", "apply", "--unattended", env=env)
        applied = self.home / "apply.args"
        args, cwd = applied.read_text().splitlines()
        self.assertEqual(args, "--unattended")
        # macOS reports /private/var for a temp folder under /var.
        self.assertEqual(os.path.realpath(cwd), os.path.realpath(self.repo))
        self.mise("run", "diff", env=env)
        self.assertEqual(applied.read_text().splitlines()[0], "--dry-run")
        applied.unlink()
        result = self.mise("run", "apply", "--upgrade", env=env, ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(applied.exists())

    def test_apply_reports_the_commit_and_a_stale_one(self):
        self.fake_mise()
        git = lambda *a: self.run_cmd("git", "-C", str(self.repo), *a).stdout.strip()
        git("init", "-q")
        git("add", ".")
        git("-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qm", "pin")
        pinned = git("rev-parse", "HEAD")
        _, status, _ = self.apply("--unattended", DOTFILES_REF=pinned)
        self.assertEqual(status, ["degraded", "fresh"])
        self.assertTrue((self.home / ".local/state/dotfiles.status").read_text().rstrip().endswith(pinned))
        # home-ops asked for another commit: its fetch failed, this one ran.
        _, status, _ = self.apply("--unattended", DOTFILES_REF="b" * 40)
        self.assertEqual(status, ["stale", "fresh"])
        # home-ops follows a branch: there is no commit to compare.
        _, status, _ = self.apply("--unattended", DOTFILES_REF="master")
        self.assertEqual(status, ["degraded", "fresh"])
        # neko's session has no git before its apt step: the commit comes from .git.
        dotgit = self.repo / ".git"
        branch = (dotgit / "HEAD").read_text().split()[1]
        self.fake("git", "exit 127")
        status = self.home / ".local/state/dotfiles.status"
        for case, head, loose, packed in (
                ("a branch, its ref loose", f"ref: {branch}", pinned, None),
                ("a branch, its ref packed", f"ref: {branch}", None, f"# pack-refs\n{'a' * 40} refs/tags/x\n{pinned} {branch}\n"),
                ("a detached HEAD", pinned, None, None),
                ("a branch with no ref", f"ref: {branch}", None, None)):
            with self.subTest(case):
                (dotgit / "HEAD").write_text(head + "\n")
                (dotgit / branch).unlink(missing_ok=True)
                (dotgit / "packed-refs").unlink(missing_ok=True)
                if loose:
                    (dotgit / branch).write_text(loose + "\n")
                if packed:
                    (dotgit / "packed-refs").write_text(packed)
                self.apply("--unattended")
                want = "unknown" if case == "a branch with no ref" else pinned
                self.assertEqual(status.read_text().split()[-1], want)

    def test_git_credential_helper_is_set_by_its_owner(self):
        # The template reads vars and names no machine: the role or module that
        # has a helper sets it, so a declared role renders its own on any machine.
        template = (ROOT / "conf.d/git/home/.config/git/config").read_text()
        self.assertNotIn("mise_env", template)
        for name in ROLES | MODULES:
            self.assertNotIn(f"'{name}'", template)
        expect = {
            "desktop-pod": None,  # git work happens in code-server (#95)
            "agent-pod": "!gh auth git-credential",
            "editor-pod": f"!{self.home}/.local/share/mise/shims/gh auth git-credential",
            "pc": None,
            "mac": None,
        }
        for machine, helper in expect.items():
            with self.subTest(machine=machine):
                self.select(machine)
                self.mise("bootstrap", "dotfiles", "apply", "--yes", "--force")
                config = (self.home / ".config/git/config").read_text()
                if helper is None:
                    self.assertNotIn("helper =", config)
                    continue
                rendered = self.run_cmd("git", "config", "--file",
                                        str(self.home / ".config/git/config"), "--get",
                                        "credential.https://github.com.helper")
                self.assertEqual(rendered.stdout.strip(), helper)
                self.assertEqual(config.count("helper ="), 1, config)
                self.assertEqual("[safe]" in config, machine == "agent-pod")

    def test_only_pc_removes_legacy_git_credentials(self):
        legacy = self.home / ".git-credentials"
        for role in ROLES:
            with self.subTest(role=role):
                self.select(role)
                legacy.write_text("placeholder\n")
                self.mise("bootstrap", "dotfiles", "apply", "--yes", "--force")
                if role == "pc":
                    self.assertFalse(legacy.exists())
                else:
                    self.assertEqual(legacy.read_text(), "placeholder\n")

    def test_pod_doctor_reports_the_last_pod_start(self):
        for machine in ("editor-pod", "desktop-pod"):
            with self.subTest(machine=machine):
                self.select(machine)
                self.mise("bootstrap", "dotfiles", "apply", "--yes", "--force")
                state = self.home / ".local/state"
                state.mkdir(parents=True, exist_ok=True)
                (state / "dotfiles.status").unlink(missing_ok=True)
                self.assertEqual(self.doctor()["pod-start"], "fail")
                for line, want in (("ok secrets 2026-11-16 abc", "pass"), ("ok fresh 2026-11-16 abc", "fail"),
                                   ("ok protect 2026-11-16 abc", "fail"),
                                   ("degraded protect 2026-11-16 abc", "fail"),
                                   ("stale secrets 2026-11-16 abc", "fail"),
                                   ("running secrets 2026-11-16 abc", "fail"),
                                   ("error secrets 2026-11-16 abc", "fail")):
                    with self.subTest(status=line):
                        (state / "dotfiles.status").write_text(line + "\n")
                        self.assertEqual(self.doctor()["pod-start"], want)

    def test_every_machine_gets_the_shared_repos(self):
        # Public repos only (#92): a fresh machine has no credentials yet.
        shared = {"home-ops", "dotfiles", "handbook", "miroir", "sento", "skills"}
        for machine in SETS:
            with self.subTest(machine=machine):
                self.select(machine)
                out = self.mise("bootstrap", "--dry-run", "--only", "repos").stdout
                clones = {line.rsplit("/", 1)[1]: line for line in out.splitlines()
                          if line.startswith("git clone")}
                self.assertEqual(shared, set(clones))
                for name in shared:
                    self.assertEqual("--branch" in clones[name], machine == "agent-pod", name)

    def test_code_server_terminal_and_shell(self):
        self.select("editor-pod")
        self.mise("bootstrap", "dotfiles", "apply", "--yes")
        settings = json.loads((self.home / ".local/share/code-server/Machine/settings.json").read_text())
        profile = settings["terminal.integrated.defaultProfile.linux"]
        self.assertEqual(settings["terminal.integrated.profiles.linux"][profile]["path"],
                         str(self.home / ".local/share/mise/installs/github-fish-shell-fish-shell/latest/fish"))
        self.assertEqual((self.home / ".config/fish/config.fish").resolve(),
                         (self.repo / "conf.d/fish/home/.config/fish/config.fish").resolve())
        self.assertEqual((self.home / ".config/starship.toml").resolve(),
                         (self.repo / "conf.d/starship/home/.config/starship.toml").resolve())
        self.assertIn("/opt/mise/usr/local/bin", (self.home / ".config/fish/conf.d/editor-pod.fish").read_text())
        self.assertFalse((self.home / ".zshrc").exists())

    def test_neko_and_cachyos_use_the_fish_layer(self):
        for machine in ("desktop-pod", "pc"):
            with self.subTest(machine=machine):
                self.select(machine)
                self.mise("bootstrap", "dotfiles", "apply", "--yes", "--force")
                for target, source in ((".config/fish/config.fish", "conf.d/fish/home/.config/fish/config.fish"),
                                       (".config/starship.toml", "conf.d/starship/home/.config/starship.toml")):
                    self.assertEqual((self.home / target).resolve(), (self.repo / source).resolve())
                self.assertIn("ef", self.mise("shell-alias", "ls").stdout)
        machine_file = self.home / ".config/fish/conf.d/pc.fish"
        self.assertIn("cachyos-config.fish", machine_file.read_text())
        self.assertIn("dotfiles_native_prompt", machine_file.read_text())

    def test_fish_config_loads(self):
        # The fish layer's config.fish, in both branches: scripts get mise's shims,
        # an interactive shell activates mise (starship only once installed).
        if not shutil.which("fish"):
            self.skipTest("fish is not installed")
        config = self.home / ".config/fish/config.fish"
        config.parent.mkdir(parents=True)
        config.symlink_to(self.repo / "conf.d/fish/home/.config/fish/config.fish")
        # fish_add_path skips a directory that does not exist yet.
        (self.home / ".local/share/mise/shims").mkdir(parents=True)
        env = {**self.env, "PATH": f"{Path(shutil.which('fish')).parent}:/usr/bin:/bin"}
        result = self.run_cmd("fish", "-c", "command -v mise; string join : $PATH", env=env)
        self.assertEqual(result.stdout.splitlines()[0], str(self.bin / "mise"))
        self.assertIn(str(self.home / ".local/share/mise/shims"), result.stdout)
        self.assertEqual(result.stderr, "")
        result = self.run_cmd("fish", "-i", "-c", "functions -q __mise_env_eval; and echo activated", env=env)
        self.assertIn("activated", result.stdout)

    LAND = ROOT / "scripts" / "land"
    MARKER = "<!-- bot-tintin:land v1 -->"
    GOOD_PATCH = (
        "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml\n"
        "--- a/.github/workflows/ci.yml\n"
        "+++ b/.github/workflows/ci.yml\n"
        "@@ -1 +1,2 @@\n"
        "-old\n"
        "+new\n")

    def comment_body(self, patch, marker=MARKER, fence="````"):
        return f"{marker}\nOne line explaining the change.\n{fence}diff\n{patch}{fence}\n"

    def land_validate(self, body, ok=True):
        comment = self.home / "comment.md"
        comment.write_text(body)
        return self.run_cmd(sys.executable, str(self.LAND), "--validate", str(comment), ok=ok)

    def test_land_validate_accepts_good_comments_and_rejects_bad_ones(self):
        good = (self.GOOD_PATCH,
                "diff --git a/.github/workflows/new.yml b/.github/workflows/new.yml\n"
                "new file mode 100755\n"
                "--- /dev/null\n"
                "+++ b/.github/workflows/new.yml\n"
                "@@ -0,0 +1 @@\n"
                "+x\n",
                # A removed hunk line `--- foo` is not a file header.
                "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml\n"
                "--- a/.github/workflows/ci.yml\n"
                "+++ b/.github/workflows/ci.yml\n"
                "@@ -1,3 +1,3 @@\n"
                " keep\n"
                "--- foo\n"
                "+bar\n",
                # A rename inside .github/workflows/.
                "diff --git a/.github/workflows/old.yml b/.github/workflows/new.yml\n"
                "similarity index 100%\n"
                "rename from .github/workflows/old.yml\n"
                "rename to .github/workflows/new.yml\n")
        for patch in good:
            with self.subTest(patch=patch.splitlines()[0]):
                result = self.land_validate(self.comment_body(patch))
                self.assertIn("diff --git a/.github/workflows/", result.stdout)
        bad = [
            ("path outside .github/workflows/", self.comment_body(
                "diff --git a/README.md b/README.md\n--- a/README.md\n+++ b/README.md\n"
                "@@ -1 +1 @@\n-a\n+b\n")),
            ("'..' component", self.comment_body(
                "diff --git a/.github/workflows/../x b/.github/workflows/../x\n"
                "--- a/.github/workflows/../x\n+++ b/.github/workflows/../x\n"
                "@@ -1 +1 @@\n-a\n+b\n")),
            ("rename out of the dir", self.comment_body(
                "diff --git a/.github/workflows/x.yml b/README.md\n"
                "rename from .github/workflows/x.yml\nrename to README.md\n")),
            ("binary patch", self.comment_body(
                "diff --git a/.github/workflows/blob b/.github/workflows/blob\n"
                "GIT binary patch\n")),
            ("symlink mode", self.comment_body(
                "diff --git a/.github/workflows/link b/.github/workflows/link\n"
                "new file mode 120000\n")),
            ("missing marker", self.comment_body(self.GOOD_PATCH, marker="no marker")),
            ("3-backtick fence", self.comment_body(self.GOOD_PATCH, fence="```")),
        ]
        for name, body in bad:
            with self.subTest(case=name):
                result = self.land_validate(body, ok=False)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertTrue(result.stderr.startswith("land:"), result.stderr)

    def test_land_validate_rejects_hidden_characters_and_stray_sections(self):
        # What the owner reads must be what git applies: no terminal
        # escapes, CR, bidi controls or non-"\n" line breaks, and no file
        # section outside a diff --git block.
        hunk = self.GOOD_PATCH.replace("+new\n", "+new{}\n")
        bad = [
            ("escape sequence", hunk.format("\x1b[2K\x1b[1A")),
            ("carriage return", hunk.format("\rname: harmless")),
            ("CRLF", self.GOOD_PATCH.replace("\n", "\r\n")),
            ("bidi override", hunk.format("‮")),
            ("bidi isolate", hunk.format("⁦")),
            ("form feed line break", hunk.format("\x0c+++ b/README.md")),
            ("NEL", hunk.format("\x85")),
            ("line separator", hunk.format(" ")),
            ("bare ---/+++ section after a workflow hunk", self.GOOD_PATCH.replace(
                "@@ -1 +1,2 @@", "@@ -1 +1 @@")
                + "--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n-a\n+b\n"),
            # The hunk claims two new lines; git ends it at the `---` anyway.
            ("bare section ending a short hunk", self.GOOD_PATCH
                + "--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n-a\n+b\n"),
            ("bare rename after a workflow hunk", self.GOOD_PATCH.replace(
                "@@ -1 +1,2 @@", "@@ -1 +1 @@")
                + "rename from .github/workflows/ci.yml\nrename to README.md\n"),
            ("section before the first diff --git", "--- a/README.md\n+++ b/README.md\n"
                "@@ -1 +1 @@\n-a\n+b\n" + self.GOOD_PATCH),
            ("bare mode line", self.GOOD_PATCH.replace("@@ -1 +1,2 @@", "@@ -1 +1 @@")
                + "new mode 120000\n"),
        ]
        for name, patch in bad:
            with self.subTest(case=name):
                result = self.land_validate(self.comment_body(patch), ok=False)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertTrue(result.stderr.startswith("land:"), result.stderr)
                self.assertEqual(result.stdout, "")
        # Non-ASCII letters and symbols are fine in workflow comments/strings.
        result = self.land_validate(self.comment_body(hunk.format(" # café ✓ 日本")))
        self.assertIn("café ✓ 日本", result.stdout)

    def land_module(self):
        loader = importlib.machinery.SourceFileLoader("land", str(self.LAND))
        spec = importlib.util.spec_from_loader("land", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module

    def land_git_env(self, global_config=""):
        # No network, no real gh: stubs in self.bin, a throwaway git config.
        config = self.home / "land-gitconfig"
        config.write_text(global_config)
        return {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin",
                "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_AUTHOR_NAME": "Owner", "GIT_AUTHOR_EMAIL": "owner@example.test",
                "GIT_COMMITTER_NAME": "Owner", "GIT_COMMITTER_EMAIL": "owner@example.test"}

    def git(self, cwd, *args, env, input=None):
        result = subprocess.run(["git", "-C", str(cwd), *args], env=env, input=input,
                                capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_land_applies_real_patches_byte_for_byte_despite_gitattributes(self):
        # A modified and a new workflow, generated by git, extracted by land
        # and applied in a clone of a branch whose .gitattributes asks for
        # ident and a filter the owner's global config defines: the
        # committed blob must be exactly the patch result.
        land = self.land_module()
        plain = self.land_git_env()
        origin = self.home / "origin"
        workflows = origin / ".github/workflows"
        workflows.mkdir(parents=True)
        self.git(origin, "init", "-q", "-b", "feature", env=plain)
        (workflows / "ci.yml").write_bytes(b"name: ci\non: push\n")
        self.git(origin, "add", "-A", env=plain)
        self.git(origin, "commit", "-qm", "base", env=plain)
        changes = {
            "modify": {".github/workflows/ci.yml":
                       "name: ci x\n# $Id$ café\non: push\n".encode()},
            "add": {".github/workflows/new.yml": b"on: x\n# $Id$\n"},
        }
        patches = {}
        for name, files in changes.items():
            for path, data in files.items():
                (origin / path).write_bytes(data)
            self.git(origin, "add", "-A", env=plain)
            patches[name] = self.git(origin, "diff", "--cached", env=plain).decode()
            self.git(origin, "reset", "-q", "--hard", env=plain)
        (origin / ".gitattributes").write_text("*.yml ident filter=evil eol=crlf\n")
        self.git(origin, "add", "-A", env=plain)
        self.git(origin, "commit", "-qm", "attributes", env=plain)
        base = self.git(origin, "rev-parse", "HEAD", env=plain).decode().strip()

        evil = self.land_git_env(
            '[filter "evil"]\n\tclean = sed s/x/CLEAN/\n\tsmudge = sed s/x/SMUDGE/\n')
        for name, files in changes.items():
            with self.subTest(patch=name), mock.patch.dict(os.environ, evil, clear=True):
                patch = land.extract_patch(self.comment_body(patches[name]))
                self.assertEqual(patch, patches[name])
                paths = land.validate_patch(patch)
                self.assertEqual(paths, sorted(files))
                clone = str(self.home / f"clone-{name}")
                self.assertEqual(land.clone_branch(str(origin), "feature", clone), base)
                self.assertIn(paths[0], land.check_in_clone(clone, patch, paths))
                land.commit_patch(clone, patch, "7")
                self.assertEqual(os.listdir(clone), [".git"])
                self.assertEqual(self.git(clone, "rev-parse", "HEAD~1", env=evil).decode().strip(),
                                 base)
                for path, data in files.items():
                    self.assertEqual(self.git(clone, "show", f"HEAD:{path}", env=evil), data)
                changed = self.git(clone, "diff", "--name-only", "HEAD~1", "HEAD", env=evil)
                self.assertEqual(changed.decode().split(), sorted(files))

    def stub_gh(self, script):
        gh = self.bin / "gh"
        gh.write_text("#!/bin/sh\n" + script)
        gh.chmod(0o755)

    def test_land_refuses_the_default_branch(self):
        land = self.land_module()
        for head, expected in (("main", "default branch"), ("feature", "no bot-tintin")):
            with self.subTest(head=head):
                self.stub_gh(f"""case "$1 $2" in
  "pr view") echo '{{"state":"OPEN","isCrossRepository":false,"headRefName":"{head}","headRefOid":"abc"}}' ;;
  "repo view") echo main ;;
  "api --paginate") echo '[]' ;;
  *) echo "unexpected gh $*" >&2; exit 1 ;;
esac
""")
                with mock.patch.dict(os.environ, self.land_git_env(), clear=True):
                    with self.assertRaisesRegex(land.LandError, expected):
                        land.land("7", "owner/repo")

    def test_land_pushes_with_gh_credential_not_the_global_helper(self):
        # The prompt shows gh's login, so git must ask gh, whatever helper
        # the global config names; and an insteadOf rewrite is refused.
        land = self.land_module()
        self.stub_gh('[ "$1 $2 $3" = "auth git-credential get" ] || exit 1\n'
                     'echo username=x-access-token; echo password=from-gh-stub\n')
        env = self.land_git_env(
            '[credential]\n\thelper = "!f() { echo password=from-global-helper; }; f"\n')
        fill = subprocess.run(["git", *land.GH_CREDENTIAL, "credential", "fill"],
                              input="protocol=https\nhost=github.com\n\n", env=env,
                              text=True, capture_output=True, timeout=60)
        self.assertEqual(fill.returncode, 0, fill.stderr)
        self.assertIn("password=from-gh-stub", fill.stdout)
        self.assertNotIn("from-global-helper", fill.stdout)

        env = self.land_git_env(
            '[url "ssh://git@example.invalid/"]\n\tinsteadOf = https://github.com/\n')
        clone = self.home / "rewritten"
        self.git(self.home, "init", "-q", str(clone), env=env)
        self.git(clone, "remote", "add", "origin", "https://github.com/owner/repo.git", env=env)
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(land.LandError, "insteadOf"):
                land.push(str(clone), "owner/repo", "feature")

    def test_land_is_not_on_the_paseo_layer(self):
        # `land` pushes as the owner, so its task lives in the person module
        # layer, which Paseo pods never load (mirrors
        # test_paseo_skills_reach_the_pods_only).
        def task_names():
            return {line.split()[0] for line in
                    self.mise("tasks", "--no-header").stdout.splitlines() if line.strip()}
        self.select("person")
        self.assertIn("land", task_names())
        self.select("agent-pod")
        self.assertNotIn("land", task_names())

    def test_land_task_passes_a_repo_value(self):
        # Declared as `flag "--repo"`, mise took it for a switch and refused
        # `--repo OWNER/NAME` with "unexpected word".
        self.select("person")
        # The command line is cut to the terminal's width; a long temp path hides the end.
        self.env["MISE_TRUNCATE"] = "false"
        result = self.mise("run", "--dry-run", "--skip-tools", "land", "38", "--repo", "owner/name")
        self.assertIn("scripts/land", result.stdout + result.stderr)
        # The dry run prints the command, cut short after the flag.
        self.assertIn("'38' --repo", result.stdout + result.stderr)
        result = self.mise("run", "--dry-run", "--skip-tools", "land", "38")
        self.assertNotIn("--repo", result.stdout + result.stderr)

    def test_paseo_general_pod_commits_as_the_bot(self):
        # The general pod's rendered git identity is the bot (static, from the
        # paseo layer's [vars]); the private pod shares the class but keeps the
        # owner's identity, and so does an unset PASEO_DATA_SCOPE.
        self.select("agent-pod")
        for scope, name, email in (("general", "bot-tintin[bot]",
                                    "356770504+bot-tintin[bot]@users.noreply.github.com"),
                                   ("private", "h-wb", "owner@example.test"),
                                   (None, "h-wb", "owner@example.test")):
            with self.subTest(scope=scope):
                env = {**self.env, "GIT_EMAIL": "owner@example.test"}
                if scope is None:
                    env.pop("PASEO_DATA_SCOPE", None)
                else:
                    env["PASEO_DATA_SCOPE"] = scope
                self.mise("bootstrap", "dotfiles", "apply", "--yes", env=env)
                lines = (self.home / ".config/git/config").read_text().splitlines()
                section = []
                for line in lines[lines.index("[user]") + 1:]:
                    if line.startswith("["):
                        break
                    section.append(line)
                user = "\n".join(section)
                self.assertIn(f"name = {name}", user)
                self.assertIn(f"email = {email}", user)


if __name__ == "__main__":
    unittest.main()
