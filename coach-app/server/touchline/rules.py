"""Who can see and change what. Pure functions: every read and write goes through here.

Anything not named here is refused. Levels, highest first: superadmin, admin (head coach), assistant, player, parent.
"""
from __future__ import annotations

import re

ROLES = ("parent", "player", "assistant", "admin", "superadmin")
LISTS = ("players", "events", "plans", "boards", "gear", "recruits", "opps", "staff", "trips", "feedback", "posts")
SINGLES = ("team", "profile", "lineup", "tags", "aidBudget", "runSolid")  # stored under the kind "one"
#: Parts of the app a head coach can switch off for one assistant.
AREAS = {"recruiting": ("recruits",), "scouting": ("opps",), "practice": ("plans", "boards"), "lineup": ("lineup",),
         "gear": ("gear",), "travel": ("trips",)}
SAFE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

PUBLIC_PLAYER = ("id", "num", "name", "pos", "also", "year", "gp", "gs", "min", "g", "a", "gaa", "sv")
EVENT = ("id", "type", "title", "date", "start", "end", "place", "result", "conf")
HIDDEN = {"assistant": {"players": ("aid", "private")}}  # never sent; kept as they were when an assistant saves


class Denied(Exception):
    """The person may not do this."""


def rank(role: str | None) -> int:
    return ROLES.index(role) if role in ROLES else -1


def staff(role: str) -> bool:
    return rank(role) >= rank("assistant")


def only(d: dict, keys) -> dict:
    return {k: d[k] for k in keys if k in d}


def blocked(ctx: dict, kind: str, rid: str) -> bool:
    """Is this part of the app switched off for this assistant?"""
    if ctx["role"] != "assistant":
        return False
    name = rid if kind == "one" else kind
    return any(name in AREAS.get(area, ()) for area in ctx.get("off", ()))


def view(records: list[dict], ctx: dict) -> list[dict]:
    """The records this person may see, each cut down to the fields they may see.

    ctx: role, uid, pids (the player's own roster id, or a parent's approved players), off (areas switched off).
    records: {"k", "id", "v", "d", "by"}.
    """
    role, pids = ctx["role"], set(ctx.get("pids") or ())
    if role in ("superadmin", "admin"):
        return [_out(r, r["d"]) for r in records]
    if role == "assistant":
        out = []
        for r in records:
            if blocked(ctx, r["k"], r["id"]) or (r["k"], r["id"]) == ("one", "aidBudget"):
                continue
            if r["k"] == "feedback" and r["by"] != ctx["uid"]:
                continue
            hide = HIDDEN["assistant"].get(r["k"])
            out.append(_out(r, {k: v for k, v in r["d"].items() if k not in hide} if hide else r["d"]))
        return out
    if role == "parent" and not pids:
        return [_out(r, r["d"]) for r in records if (r["k"], r["id"]) == ("one", "team")]
    if role not in ("player", "parent"):
        return []
    plans = [r for r in records if r["k"] == "plans" and r["d"].get("shared") is True] if role == "player" else []
    used = {b.get("play") for r in plans for b in r["d"].get("blocks", [])}
    out = []
    for r in records:
        d = _family(r, role, pids, used, ctx["uid"])
        if d is not None:
            out.append(_out(r, d))
    return out


def _out(r: dict, d) -> dict:
    return {"k": r["k"], "id": r["id"], "v": r["v"], "d": d}


def _family(r: dict, role: str, pids: set, used: set, uid: int):
    """What a player or a parent sees of one record, or None."""
    k, d = r["k"], r["d"]
    if k == "players":
        keep = only(d, PUBLIC_PLAYER)
        if role == "player" and r["id"] in pids:
            keep.update(only(d, ("status", "back")))
        return keep
    if k == "events":
        if role == "parent" and d.get("type") != "Match":
            return None
        keep = only(d, EVENT)
        if role == "player" and isinstance(d.get("att"), dict):
            keep["att"] = {p: v for p, v in d["att"].items() if p in pids}
        return keep
    if k == "posts":
        return d if d.get("to") in ("everyone", "players" if role == "player" else "parents") else None
    if k == "trips":
        if not pids & set(d.get("party") or ()):
            return None
        keep = only(d, ("id", "title", "date", "leave", "back") + (("transport", "hotel", "plan") if role == "player" else ()))
        keep["party"] = [p for p in d.get("party") or () if p in pids]
        return keep
    if k == "feedback":
        return d if r["by"] == uid else None
    if k == "one":
        if r["id"] in ("team",):
            return d
        if r["id"] == "profile":
            return only(d, ("conference", "field", "theme"))
        if role == "player" and r["id"] in ("tags", "runSolid"):
            return d
        if role == "player" and r["id"] == "lineup" and isinstance(d, dict) and d.get("shared") is True:
            return only(d, ("shape", "primary", "slots", "shared"))
        return None
    if role != "player":
        return None
    if k == "plans":
        return d if d.get("shared") is True else None
    if k == "boards":
        return d if d.get("shared") is True or r["id"] in used else None
    if k == "opps":
        return d if d.get("shared") is True else None
    if k == "gear":
        return only(d, ("id", "item", "tag", "size", "holder", "due")) if d.get("holder") in pids else None
    return None


def write(ctx: dict, kind: str, rid: str, old: dict | None, new, by: int | None):
    """Check one change and return what to store (None to delete). Raises Denied or ValueError.

    old: what is stored now, or None. by: who first saved it.
    """
    role = ctx["role"]
    if kind == "one":
        if rid not in SINGLES:
            raise ValueError("unknown record")
    elif kind not in LISTS:
        raise ValueError("unknown record")
    if new is not None:
        _shape(kind, rid, new)
    if kind == "feedback":
        if old is not None and by != ctx["uid"] and rank(role) < rank("admin"):
            raise Denied("That note belongs to someone else.")
        if old is not None and new is not None:
            raise Denied("Notes can't be changed, only deleted.")
        return new
    if not staff(role):
        raise Denied("Only coaches can change this.")
    if role in ("superadmin", "admin"):
        return new
    # An assistant coach.
    if blocked(ctx, kind, rid) or kind == "staff" or (kind == "one" and rid in ("team", "profile", "aidBudget")):
        raise Denied("The head coach manages this.")
    if kind == "recruits":
        if old is None or new is None:
            raise Denied("Only the head coach adds or removes recruits. You can log contacts.")
        before, after = old.get("log") or [], new.get("log") or []
        same = {k: v for k, v in old.items() if k != "log"} == {k: v for k, v in new.items() if k != "log"}
        if not same or after[:len(before)] != before:
            raise Denied("You can log contacts. The head coach changes the rest.")
        return new
    hide = HIDDEN["assistant"].get(kind)
    if hide and new is not None:
        new = {k: v for k, v in new.items() if k not in hide}
        new.update(only(old or {}, hide))
    return new


NUM = (int, float)


def _shape(kind: str, rid: str, d) -> None:
    """Refuse anything the app would never send."""
    if kind == "one":
        want = {"team": str, "profile": dict, "lineup": dict, "tags": list, "aidBudget": NUM, "runSolid": bool}[rid]
        if not isinstance(d, want):
            raise ValueError("wrong kind of value")
        return
    if not isinstance(d, dict) or d.get("id") != rid:
        raise ValueError("a record must carry its own id")
    if kind == "posts" and d.get("to") not in ("everyone", "players", "parents", "staff"):
        raise ValueError("choose who the announcement is for")
    if kind == "plans" and not all(isinstance(b, dict) for b in d.get("blocks", [])):
        raise ValueError("bad session")
    if kind == "boards":
        _drawing(d)


def _drawing(d: dict) -> None:
    """Ids and numbers in a drawing end up inside its picture, so they must be plain ids and numbers."""
    def ident(v):
        if not isinstance(v, str) or not SAFE.match(v):
            raise ValueError("bad drawing")

    def number(v):
        if isinstance(v, bool) or not isinstance(v, NUM) or not -1000 <= v <= 1000:
            raise ValueError("bad drawing")

    def point(p):
        if not isinstance(p, list) or len(p) != 2:
            raise ValueError("bad drawing")
        for n in p:
            number(n)

    try:
        for g in [*d.get("gear", []), *d.get("extra", [])]:
            ident(g["id"])
            ident(g.get("kind") or g.get("side"))
            for k in ("x", "y", "w", "h"):
                if k in g:
                    number(g[k])
        for f in d.get("frames", []):
            for part in ("pos", "bend"):
                for k, p in f.get(part, {}).items():
                    ident(k)
                    point(p)
            ball = f.get("ball") or {}
            for k, v in ball.items():
                ident(v) if isinstance(v, str) else point(v) if isinstance(v, list) else number(v) if v is not None else None
        if d.get("view") is not None:
            ident(d["view"])
        for k, v in (d.get("rules") or {}).items():
            if k != "custom" and not isinstance(v, bool):
                ident(v) if isinstance(v, str) else number(v)
    except (AttributeError, KeyError, TypeError) as e:
        raise ValueError("bad drawing") from e
