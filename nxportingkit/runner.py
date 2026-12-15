"""Runs a port's steps in order and reports in the event protocol OpSheet.qml renders:
plan, step (run|ok|skip|fail), log, progress, done."""
import json
import os
import shutil
import threading
import time

from . import catalog, gamefile, net, nsp, settings
from .steps import REGISTRY, Skip, StepError
from .steps.context import Ctx


def preflight(port: dict, game: str, out_dir: str) -> str | None:
    """Returns a message when the run cannot start, else None."""
    if port.get("blocked"):
        return "This port " + port["blocked"] + "."
    if port["status"] == "soon" or not port["steps"]:
        return "This port is not ready to install yet."
    if port.get("kind") != "app":      # 1.2.0: an app needs no game files
        g = gamefile.inspect(game, port.get("input", {}))
        if not g["ok"]:
            return g["error"]
    if any(s.get("type") == "pack_nsp" for s in port["steps"]) and not settings.keys_present():
        return "Add your prod.keys in Settings first."
    need = int(float(port.get("disk_gb", 0)) * (1 << 30))
    if need:
        try:
            os.makedirs(out_dir, exist_ok=True)
            from . import paths
            for label, where in (("output", out_dir), ("work", paths.work_dir())):
                free = shutil.disk_usage(where).free
                if free < need:
                    return (f"Not enough free space on the {label} drive: about {need / 2**30:.0f} GB needed, "
                            f"{free / 2**30:.1f} GB free.")
        except OSError:
            pass
    return None


def group_steps(steps: list) -> list:
    """Consecutive steps with the same title show as one line: [[title, first_index, last_index], ...]."""
    groups: list = []
    for i, s in enumerate(steps):
        t = s.get("title", s["type"])
        if groups and groups[-1][0] == t:
            groups[-1][2] = i
        else:
            groups.append([t, i, i])
    return groups


def app_title_id(port: dict, requested: str | None) -> str:
    """1.2.0: the title ID an app's build uses: the one the user chose on the page, else a new random one when the
    setting asks for it, else "" (the port's own). Games always keep their own."""
    if port.get("kind") != "app":
        return ""
    if requested:
        return requested.upper() if nsp.valid_app_title_id(requested) else ""
    return nsp.random_title_id() if settings.load().get("random_title_id") else ""


def run_port(port: dict, game: str, out_dir: str, emit, cancel: threading.Event, options: dict | None = None,
             title_id: str | None = None) -> bool:
    ctx = Ctx(port, game, out_dir, emit, cancel)
    if port.get("kind") != "app":
        g = gamefile.inspect(game, port.get("input", {}))
        if g.get("path"):                   # a package found inside a chosen folder
            ctx.game = g["path"]
    ctx.title_id = app_title_id(port, title_id)
    steps = port["steps"]
    groups = group_steps(steps)
    of = {i: gi for gi, grp in enumerate(groups) for i in range(grp[1], grp[2] + 1)}
    emit({"type": "plan", "steps": [grp[0] for grp in groups]})
    net.clear_dir(ctx.work)
    os.makedirs(out_dir, exist_ok=True)
    # 1.1.0: the build options the user chose ({options} in a step's arguments: this file).
    os.makedirs(ctx.work, exist_ok=True)
    chosen = catalog.resolve_options(port, options)
    with open(os.path.join(ctx.work, "options.json"), "w", encoding="utf-8") as f:
        json.dump(chosen, f, indent=1)
    if chosen:
        emit({"type": "log", "text": "Settings: " + ", ".join(f"{k} {v}" for k, v in chosen.items())})
    started = time.time()
    for i, s in enumerate(steps):
        gi = of[i]
        if i == groups[gi][1]:
            emit({"type": "step", "i": gi, "state": "run"})
        try:
            REGISTRY[s["type"]](s, ctx)
            if i == groups[gi][2]:
                emit({"type": "step", "i": gi, "state": "ok"})
        except Skip:
            if i == groups[gi][2]:
                emit({"type": "step", "i": gi, "state": "skip"})
        except StepError as e:
            emit({"type": "step", "i": gi, "state": "fail"})
            emit({"type": "done", "ok": False, "message": str(e)})
            return False
        except Exception as e:  # noqa: BLE001
            emit({"type": "step", "i": gi, "state": "fail"})
            emit({"type": "log", "text": f"{type(e).__name__}: {e}"})
            emit({"type": "done", "ok": False, "message": "Something went wrong. Open Details to see more."})
            return False
    shutil.rmtree(ctx.work, ignore_errors=True)
    nsp = ctx.vars.get("nsp")
    emit({"type": "done", "ok": True, "message": "Done. Your NSP is ready.", "path": nsp or out_dir})
    return True
