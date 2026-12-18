"""pack_nsp: turn a loader, a game and its files into an installable NSP with hacBrewPack and the user's keys."""
import glob
import os
import re
import shutil

from .. import net, nsp, paths, settings
from . import StepError, step
from .filesystem import _transfer
from .tool import find_tool, run


def _safe_name(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "", s).strip()


@step("pack_nsp")
def pack_nsp(s: dict, ctx) -> None:
    meta = ctx.port.get("nsp") or {}
    for k in ("title", "title_id", "publisher"):
        if not meta.get(k):
            raise StepError("This port does not say how to name its NSP.")
    if not re.fullmatch(r"[0-9A-Fa-f]{16}", meta["title_id"]):
        raise StepError("This port has an invalid title ID.")
    # 1.2.0: an app may be built under another title ID (the user's choice: random, or one they keep).
    title_id = (getattr(ctx, "title_id", "") or meta["title_id"]).upper()
    if not settings.keys_present():
        raise StepError("prod.keys is not set up yet. Add it in Settings.")
    exe = find_tool("hacbrewpack")
    if not exe:
        raise StepError("A required component is missing. Reinstall NX Porting Kit.")

    exefs, romfs = s.get("exefs", {}), s.get("romfs", [])
    stage = os.path.join(ctx.work, "nsp_stage")
    net.clear_dir(stage)
    for d in ("exefs", "romfs", "control", "out"):
        os.makedirs(os.path.join(stage, d), exist_ok=True)

    for key, name in (("main", "main"), ("npdm", "main.npdm")):
        src = ctx.path(exefs[key])
        if not os.path.isfile(src):
            raise StepError("The loader files are missing.")
        shutil.copyfile(src, os.path.join(stage, "exefs", name))   # hacbrewpack edits the npdm in place
    total = 0
    for item in romfs:
        src = ctx.path(item["from"])
        if not os.path.isfile(src):
            raise StepError(f"Missing file for the NSP: {os.path.basename(src)}")
        _transfer(src, os.path.join(stage, "romfs", item["to"]), False)
        total += os.path.getsize(src)
    ctx.log(f"NSP contents: {len(romfs)} files, {total / 1e6:.0f} MB")

    icon = ctx.path(s["icon"]) if s.get("icon") else os.path.join(ctx.port["_dir"], ctx.port.get("icon", "icon.png"))
    # 1.2.1: "icon_from" names an NRO whose own icon the NSP takes (an app's release picks its icon, not the catalog).
    if s.get("icon_from"):
        own = os.path.join(ctx.work, "nro_icon.jpg")
        if nsp.nro_icon(ctx.path(s["icon_from"]), own):
            icon = own
            ctx.log("Icon: the one inside the app")
        else:
            ctx.log("Icon: the app has none, using the library picture")
    if not os.path.isfile(icon):
        raise StepError("The port has no icon for the HOME Menu.")
    # 1.2.0: "version_from" names an NRO in the work folder whose own version the NSP takes (an app's release).
    version = str(meta.get("version") or ctx.port.get("version", "1.0.0"))
    if s.get("version_from"):
        version = nsp.nro_version(ctx.path(s["version_from"])) or version
    ctx.log(f"Title ID {title_id}, version {version}")
    nsp.write_control(os.path.join(stage, "control"), icon, meta["title"], meta["publisher"], version, title_id)

    ctx.log("Packing the NSP. This takes a few minutes for a large game.")
    ctx.progress(-1, "Packing")
    run([exe, "--keyset", settings.keys_path(), "--titleid", title_id.lower(), "--exefsdir", "exefs",
         "--romfsdir", "romfs", "--controldir", "control", "--nologo", "--nspdir", "out", "--ncadir", "nca",
         "--tempdir", "temp", "--backupdir", "backup"], stage, ctx, "hacBrewPack")

    built = glob.glob(os.path.join(stage, "out", "*.nsp"))
    if not built:
        raise StepError("Packing finished but no NSP came out. Check that prod.keys is complete and current.")
    os.makedirs(ctx.out, exist_ok=True)
    final = os.path.join(ctx.out, f"{_safe_name(meta['title'])} [{title_id}][v{_safe_name(version)}].nsp")
    if os.path.exists(final):
        os.remove(final)
    shutil.move(built[0], final)
    ctx.vars["nsp"] = final
    ctx.log(f"NSP ready: {final} ({os.path.getsize(final) / 1e6:.0f} MB)")
    shutil.rmtree(stage, ignore_errors=True)
