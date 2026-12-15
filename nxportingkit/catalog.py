"""The game library.

Three sources, merged by id (later wins):
  1. ports bundled with the app            <app>/ports/<id>/port.json
  2. the catalog (catalog.zip)             games.json and each game's port.json and icon; cached under ports/<id>/
  3. ports the user dropped in             %LOCALAPPDATA%/NX Porting Kit/ports/<id>/port.json

Adding a game never touches the app: add a folder with a port.json (or a catalog entry that points at one).
A port may need a newer app than the one running (it names a step type the app does not know, or says
`requires_app`). Such a port still shows in the library, flagged "needs update".
"""
import json
import os
import zipfile

from . import net, paths, settings
from .steps import KNOWN_STEPS

STATUSES = ("stable", "beta", "soon")
KINDS = ("game", "app")
# 1.1.0: the catalog's source repository is private; its published form is one file, catalog.zip, on the prerelease
# tagged "catalog" of the app's own public repository (never the "latest" release the updater reads). Built in, never
# shown. NXPK_DEV_ASSETS can map "zhtipu/nx-porting-kit/catalog.zip" to a local file.
CATALOG_REPO, CATALOG_TAG, CATALOG_ASSET = "zhtipu/nx-porting-kit", "catalog", "catalog.zip"


def _ver(s: str) -> tuple:
    out = []
    for part in str(s).split("."):
        try:
            out.append(int(part))
        except ValueError:
            out.append(0)
    return tuple(out)


def _read(path: str):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _validate(m: dict) -> dict:
    """Fills defaults and records why a port cannot run here (m['blocked'])."""
    m.setdefault("name", m.get("id", "?"))
    m.setdefault("status", "stable")
    if m["status"] not in STATUSES:
        m["status"] = "beta"
    m.setdefault("steps", [])
    m.setdefault("tagline", "")
    m.setdefault("accent", "")
    if m.get("kind") not in KINDS:     # 1.2.0: "app" (a homebrew app: no game files) or "game"
        m["kind"] = "game"
    reasons = []
    if _ver(m.get("requires_app", "0")) > _ver(paths.APP_VERSION):
        reasons.append(f"needs NX Porting Kit {m['requires_app']} or newer")
    unknown = sorted({s.get("type", "?") for s in m["steps"]} - KNOWN_STEPS)
    if unknown:
        reasons.append("uses a step this version does not have (" + ", ".join(unknown) + ")")
    m["blocked"] = "; ".join(reasons)
    return m


def _load_folder(root: str, out: dict) -> None:
    if not os.path.isdir(root):
        return
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        m = _read(os.path.join(folder, "port.json"))
        if not isinstance(m, dict) or not m.get("id"):
            continue
        m["_dir"] = folder
        out[m["id"]] = _validate(m)


ICON_TYPES = (".png", ".jpg", ".jpeg", ".ico")


def _read_catalog_zip(path: str) -> dict:
    """{id: {"port": dict, "icon": (name, bytes) or None}} from catalog.zip: games.json ({"games": [{"id"}]}) and, per
    game, ports/<id>/port.json and the icon its "icon" field names. Entries with a bad path or no port.json are
    skipped; nothing in the zip is written anywhere by name."""
    out = {}
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        games = json.loads(zf.read("games.json").decode("utf-8")).get("games", [])
        for g in games:
            gid = str(g.get("id", ""))
            if not gid or not all(c.isalnum() or c in "-_" for c in gid):
                continue
            base = f"ports/{gid}/"
            if base + "port.json" not in names:
                continue
            m = json.loads(zf.read(base + "port.json").decode("utf-8"))
            if not isinstance(m, dict) or m.get("id") != gid:
                continue
            icon = None
            icon_name = os.path.basename(str(m.get("icon", "")))
            if icon_name and os.path.splitext(icon_name)[1].lower() in ICON_TYPES and base + icon_name in names:
                icon = (icon_name, zf.read(base + icon_name))
            out[gid] = {"port": m, "icon": icon}
    return out


def refresh_remote(force: bool = False) -> dict:
    """Fetches catalog.zip and stores each game's port.json and icon in ports/<id>/.
    Returns {ok, new: [names], updated: [names], error}. `force` ignores the auto-check setting (the button)."""
    if os.environ.get("NXPK_OFFLINE") and not net.dev_override(f"{CATALOG_REPO}/{CATALOG_ASSET}"):
        return {"ok": False, "new": [], "updated": [], "error": "Offline mode."}
    if not force and not settings.load().get("check_catalog"):
        return {"ok": True, "new": [], "updated": [], "error": ""}
    try:
        local = net.dev_override(f"{CATALOG_REPO}/{CATALOG_ASSET}")
        if local:
            path = local
        else:
            path = os.path.join(paths.cache_dir(), "catalog.zip")
            net.download(net.release_asset_url(CATALOG_REPO, CATALOG_TAG, CATALOG_ASSET), path)
        games = _read_catalog_zip(path)
    except (net.NetError, OSError, ValueError, KeyError, zipfile.BadZipFile):
        return {"ok": False, "new": [], "updated": [],
                "error": "Could not reach the game list. Check your connection and try again."}
    # 1.1.1: a game counts as updated when anything in its manifest changed (Bourne went from "soon" to "beta" at the
    # same version 0.1.0, and 1.1.0 saw no change, so the library kept showing "Coming soon" until a restart).
    known = {p["id"]: _comparable(p) for p in load_all()}
    new, updated = [], []
    for gid, g in games.items():
        m = g["port"]
        folder = os.path.join(paths.ports_dir(), gid)
        os.makedirs(folder, exist_ok=True)
        if g["icon"]:
            with open(os.path.join(folder, g["icon"][0]), "wb") as f:
                f.write(g["icon"][1])
        with open(os.path.join(folder, "port.json"), "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2)
        name = m.get("name", gid)
        if gid not in known:
            new.append(name)
        elif known[gid] != _comparable(_validate(json.loads(json.dumps(m)))):   # same defaults on both sides
            updated.append(name)
    return {"ok": True, "new": new, "updated": updated, "error": ""}


def _comparable(m: dict) -> str:
    """A manifest as the catalog has it, for change detection: without the fields the app adds when it loads one."""
    return json.dumps({k: v for k, v in m.items() if k not in ("_dir", "blocked", "icon_url")}, sort_keys=True)


def load_all() -> list:
    found: dict = {}
    _load_folder(paths.bundled("ports"), found)
    _load_folder(paths.ports_dir(), found)
    return sorted(found.values(), key=lambda m: (m.get("order", 100), m["name"].lower()))


def public_view(m: dict) -> dict:
    """What the UI gets: no step internals, an icon URL it can show."""
    icon = ""
    if m.get("icon"):
        p = os.path.join(m["_dir"], m["icon"])
        if os.path.isfile(p):
            icon = "file:///" + p.replace("\\", "/")
    return {
        "id": m["id"], "name": m["name"], "tagline": m["tagline"], "status": m["status"],
        "version": m.get("version", ""), "accent": m["accent"], "icon": icon, "blocked": m["blocked"],
        "input": m.get("input", {}), "about": m.get("about", ""), "notes": m.get("notes", []),
        "outputs": m.get("outputs_help", ""),
        "steps": [t for t, _, _ in __import__("nxportingkit.runner", fromlist=["x"]).group_steps(m["steps"])],
        "needs_keys": any(s.get("type") == "pack_nsp" for s in m["steps"]),
        "options": public_options(m),
        "kind": m["kind"],
        "title_id": str((m.get("nsp") or {}).get("title_id", "")).upper(),
    }


def public_options(m: dict) -> list:
    """The port's build options for the UI (1.1.0): [{id, label, hint, choices: [{value, label}], default}], each
    with a valid default (the port's recommended choice). Malformed entries are left out."""
    out = []
    for o in m.get("options", []) or []:
        if not isinstance(o, dict) or not o.get("id") or not isinstance(o.get("choices"), list):
            continue
        choices = [{"value": str(c.get("value")), "label": str(c.get("label", c.get("value")))}
                   for c in o["choices"] if isinstance(c, dict) and c.get("value") is not None]
        if not choices:
            continue
        values = [c["value"] for c in choices]
        default = str(o.get("default", values[0]))
        out.append({"id": str(o["id"]), "label": str(o.get("label", o["id"])), "hint": str(o.get("hint", "")),
                    "choices": choices, "default": default if default in values else values[0]})
    return out


def resolve_options(m: dict, chosen: dict | None) -> dict:
    """The values a build uses: the user's choice where it is one of the option's choices, else its default."""
    chosen = chosen or {}
    values = {}
    for o in public_options(m):
        v = str(chosen.get(o["id"], o["default"]))
        values[o["id"]] = v if v in [c["value"] for c in o["choices"]] else o["default"]
    return values
