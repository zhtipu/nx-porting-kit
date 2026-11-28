"""Looks at what the user picked and says whether it is the game this port needs. Read-only, fast."""
import os
import struct

STFS_MAGICS = (b"CON ", b"LIVE", b"PIRS")


def read_stfs_header(path: str):
    try:
        with open(path, "rb") as f:
            head = f.read(0x600)
    except OSError:
        return None
    if len(head) < 0x500 or head[:4] not in STFS_MAGICS:
        return None
    title_id = struct.unpack(">I", head[0x360:0x364])[0]
    name = head[0x411:0x411 + 0x80].decode("utf-16-be", errors="ignore").split("\0")[0]
    return {"title_id": f"{title_id:08X}", "name": name}


def xex_title_id(head: bytes):
    """The title ID in a default.xex header (XEX2: the execution info's title ID), or None."""
    if len(head) < 24 or head[:4] != b"XEX2":
        return None
    count = struct.unpack(">I", head[20:24])[0]
    for i in range(min(count, 64)):
        at = 24 + i * 8
        if at + 8 > len(head):
            return None
        key, value = struct.unpack(">II", head[at:at + 8])
        if key == 0x00040006 and value + 16 <= len(head):  # execution info: media, version, base version, title ID
            return f"{struct.unpack('>I', head[value + 12:value + 16])[0]:08X}"
    return None


ISO_PARTITIONS = (0, 0xFD90000, 0x18300000, 0x2080000)
ISO_MAGIC = b"MICROSOFT*XBOX*MEDIA"


def read_iso_xex(path: str):
    """The first 64 KB of default.xex in an Xbox disc image (XDVDFS), or None when it is not one."""
    try:
        with open(path, "rb") as f:
            for base in ISO_PARTITIONS:
                f.seek(base + 32 * 2048)
                desc = f.read(28)
                if len(desc) < 28 or desc[:20] != ISO_MAGIC:
                    continue
                root_sector, root_size = struct.unpack("<II", desc[20:28])
                f.seek(base + root_sector * 2048)
                table = f.read(min(root_size, 1 << 20))
                # The root directory's binary tree: find default.xex.
                todo, seen = [0], set()
                while todo:
                    off = todo.pop()
                    if off in seen or off + 14 > len(table):
                        continue
                    seen.add(off)
                    left, right = struct.unpack("<HH", table[off:off + 4])
                    if left == 0xFFFF:
                        continue
                    start, size = struct.unpack("<II", table[off + 4:off + 12])
                    n = table[off + 13]
                    name = table[off + 14:off + 14 + n].decode("latin-1").lower()
                    if name == "default.xex":
                        f.seek(base + start * 2048)
                        return f.read(min(size, 0x10000))
                    if left:
                        todo.append(left * 4)
                    if right:
                        todo.append(right * 4)
                return b""
    except OSError:
        return None
    return None


def _walk(root: str, depth: int):
    root = os.path.abspath(root)
    base = root.count(os.sep)
    for d, dirs, files in os.walk(root):
        if d.count(os.sep) - base >= depth:
            dirs[:] = []
        yield d, files


def inspect(path: str, spec: dict) -> dict:
    """spec = the port's "input": {"title_ids": ["5841120C"], ...}. Returns {ok, kind, label, error}."""
    wanted = {t.upper() for t in spec.get("title_ids", [])}
    if not path or not os.path.exists(path):
        return {"ok": False, "error": "Pick the game file or its folder."}

    if os.path.isfile(path):
        xex = read_iso_xex(path)
        if xex is not None:  # a disc image (1.1.0)
            tid = xex_title_id(xex)
            if not tid:
                return {"ok": False, "error": "That disc image has no game on it."}
            if wanted and tid not in wanted:
                return {"ok": False, "error": "That disc image is a different game."}
            return {"ok": True, "kind": "disc", "label": os.path.basename(path)}
        h = read_stfs_header(path)
        if not h:
            return {"ok": False, "error": "That is not an Xbox 360 game package or disc image."}
        if wanted and h["title_id"] not in wanted:
            return {"ok": False, "error": f"That package is {h['name'] or h['title_id']}, not this game."}
        return {"ok": True, "kind": "package", "label": h["name"] or os.path.basename(path)}

    other = []
    seen = 0
    for d, files in _walk(path, 3):
        xex_name = next((f for f in files if f.lower() == "default.xex"), None)
        if xex_name:
            try:
                with open(os.path.join(d, xex_name), "rb") as f:
                    tid = xex_title_id(f.read(0x10000))
            except OSError:
                tid = None
            if wanted and tid and tid not in wanted:
                return {"ok": False, "error": "That folder holds a different game."}
            return {"ok": True, "kind": "folder", "label": os.path.basename(d) or d}
        for f in files:
            if "." in f or seen > 256:
                continue
            full = os.path.join(d, f)
            try:
                if os.path.getsize(full) < 0xA000:
                    continue
            except OSError:
                continue
            seen += 1
            h = read_stfs_header(full)
            if not h:
                continue
            if not wanted or h["title_id"] in wanted:
                return {"ok": True, "kind": "package", "label": h["name"] or f, "path": full}
            other.append(h["name"] or h["title_id"])
    if other:
        return {"ok": False, "error": "This folder has " + ", ".join(sorted(set(other))[:3]) + " but not this game."}
    return {"ok": False, "error": "No game found there. Pick the package file or the folder that holds default.xex."}
