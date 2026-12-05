"""Add ../steam-shortcuts.toml to every Steam account's library; --check only reports.

Steam reads userdata/<account>/config/shortcuts.vdf when it starts and writes it
when it exits, so nothing is written while Steam runs.
"""
import os
from pathlib import Path
import sys
import tomllib
import zlib

MAP, STRING, END = 0x00, 0x01, 0x08
FIXED = {0x02: 4, 0x03: 4, 0x07: 8}
STEAM = Path.home() / ".local/share/Steam"
DECLARED = Path(__file__).resolve().parents[1] / "steam-shortcuts.toml"


def cstring(buf, i):
    end = buf.index(b"\0", i)
    return buf[i:end], end + 1


def read_map(buf, i):
    items = []
    while True:
        kind = buf[i]
        i += 1
        if kind == END:
            return items, i
        key, i = cstring(buf, i)
        if kind == MAP:
            value, i = read_map(buf, i)
        elif kind == STRING:
            value, i = cstring(buf, i)
        elif kind in FIXED:
            value, i = buf[i:i + FIXED[kind]], i + FIXED[kind]
        else:
            raise ValueError(f"unknown VDF field type {kind:#x} at byte {i - 1}")
        items.append([kind, key, value])


def write_map(items):
    out = bytearray()
    for kind, key, value in items:
        out += bytes([kind]) + key + b"\0"
        out += write_map(value) if kind == MAP else value + b"\0" if kind == STRING else value
    return bytes(out) + bytes([END])


def field(entry, name):
    return next((item for item in entry if item[1].lower() == name.lower().encode()), None)


def entry(name, exe, start_dir):
    appid = (zlib.crc32((exe + name).encode()) | 0x80000000).to_bytes(4, "little")
    strings = {"AppName": name, "Exe": exe, "StartDir": start_dir, "icon": "", "ShortcutPath": "",
               "LaunchOptions": "", "DevkitGameID": "", "FlatpakAppID": ""}
    ints = {"IsHidden": 0, "AllowDesktopConfig": 1, "AllowOverlay": 1, "OpenVR": 0, "Devkit": 0,
            "DevkitOverrideAppID": 0, "LastPlayTime": 0}
    return ([[0x02, b"appid", appid]]
            + [[STRING, k.encode(), v.encode()] for k, v in strings.items()]
            + [[0x02, k.encode(), v.to_bytes(4, "little")] for k, v in ints.items()]
            + [[MAP, b"tags", []]])


def steam_running():
    for proc in Path("/proc").iterdir():
        try:
            if proc.name.isdigit() and (proc / "comm").read_text().strip() == "steam":
                return True
        except OSError:
            pass
    return False


def apply(path, declared, check):
    if path.exists():
        buf = path.read_bytes()
        top, end = read_map(buf, 0)
        if end != len(buf):
            raise ValueError(f"{path}: {len(buf) - end} bytes after the end")
        shortcuts = next((item[2] for item in top if item[0] == MAP and item[1].lower() == b"shortcuts"), None)
        if shortcuts is None:
            raise ValueError(f"{path}: no shortcuts map")
    else:
        shortcuts, top = [], None
    changed = []
    for name, spec in declared.items():
        exe = '"' + os.path.expanduser(spec["exe"]) + '"'
        start_dir = '"' + os.path.expanduser(spec.get("start_dir", "~")) + '"'
        current = next((e[2] for e in shortcuts if e[0] == MAP
                        and (f := field(e[2], "AppName")) and f[2] == name.encode()), None)
        if current is None:
            index = max((int(e[1]) for e in shortcuts if e[1].isdigit()), default=-1) + 1
            shortcuts.append([MAP, str(index).encode(), entry(name, exe, start_dir)])
            changed.append((f"added {name}", f"{name} is missing"))
            continue
        for key, want in (("Exe", exe), ("StartDir", start_dir)):
            item = field(current, key)
            if item is None:
                current.append([STRING, key.encode(), want.encode()])
            elif item[2] != want.encode():
                item[2] = want.encode()
            else:
                continue
            changed.append((f"set {name}'s {key}", f"{name}'s {key} differs"))
    if changed and not check:
        top = top or [[MAP, b"shortcuts", shortcuts]]
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".vdf.tmp")
        temp.write_bytes(write_map(top))
        os.replace(temp, path)
    return changed


def main():
    check = "--check" in sys.argv[1:]
    declared = tomllib.loads(DECLARED.read_text())
    accounts = sorted(p for p in (STEAM / "userdata").glob("*") if p.is_dir() and p.name.isdigit() and p.name != "0")
    if not accounts:
        print("no Steam account has signed in on this machine yet")
        return 1 if check else 0
    if not check and steam_running():
        print("[warn] Steam is running and would overwrite its shortcuts: they are added at its next start")
        return 0
    missing = False
    for account in accounts:
        changed = apply(account / "config/shortcuts.vdf", declared, check)
        for done, pending in changed:
            print(f"account {account.name}: {pending if check else done}")
        missing |= bool(changed)
    return 1 if check and missing else 0


if __name__ == "__main__":
    sys.exit(main())
