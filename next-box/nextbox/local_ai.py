"""Snap's read-back with a local AI (Ollama) at home, so photos are read on the home network, never by Anthropic.

`NEXTBOX_AI=local` (SPEC §8) swaps `scan.claude_vision` for `local_vision`: the same VisionFn, the same prompt
(`scan.build_prompt`, never a copy of it), the same reply format (`scan.reply_format`, sent to Ollama's
POST /api/chat as `format`, its structured output) and the same ReadBack back. Anything that goes wrong is a
`scan.ReadBackFailed` with one plain sentence that never quotes the reply, like claude_vision's.

Home only: a hosted Next Box (`Settings.hosted`) can't reach a home network, so there `NEXTBOX_AI=local` is
refused. The address (`NEXTBOX_LOCAL_AI_URL`) must be http(s) to this computer (loopback) or a private home
network address (10.x, 172.16-31.x, 192.168.x, fc00::/7); anything else is refused before a photo is sent.

How it reads (`NEXTBOX_LOCAL_READ`, `STRATEGIES`; SPEC §8.8). A small model asked for the whole read-back as JSON in
one go, thinking off, loses its place down the rows and says it's sure anyway; even asked for a plain list and then
for JSON made from it, the second (text only) call got every ✓ wrong. Asked one plain question in plain words, it
read every mark right. So:
- "list" (the default): one call, the photo and `local_list.list_prompt` (build_prompt's rules where they still
  apply, the person's marks by short names, the answer as "task words | mark" lines and CODE/WIN/NOTES lines), no
  `format`; the answer is read in code (`local_list.parse`), never by a second AI call. The model says nothing
  about how sure it is: each mark gets a fixed confidence (`local_list.CLEAR`, `LIKELY`, `UNSURE`). Every mark the
  person can pick has a name, so custom marks read this way too; in the one case two would share a name it reads
  two-step instead (`local_list.mark_names`).
- "two-step": call 1 sends the photo with build_prompt's text and asks for a plain list (each row's task words and
  mark, the code, the notes, the win), no `format`; call 2, text only (no photo), turns that list into the reply
  format (with each row's task words, `rows_schema`).
- "rows": one call, the reply format with a "task" (the row's printed words) before each row's "mark".
- "direct": one call, the reply format as it is (what Next Box did before 2.5.0).
- "think": like direct, with the model's thinking on (and a longer wait).
The task words only keep the model on track: they're dropped before the ReadBack is made, never kept or logged
(only `nextbox snap try` shows them, on the owner's screen). Every ReadBack from here is marked `local`, so Snap
holds its marks for the person (scan._match) unless NEXTBOX_LOCAL_AUTO_APPLY=1.

Only when someone taps Read back (or the owner runs `nextbox snap try`): never automatic. Neither what was sent
nor what came back (any call's) is logged or kept here; only `nextbox snap try --raw` prints a reply, on the
owner's own screen. The one other contact is `nextbox doctor` asking which models it has
(GET /api/tags, `list_models`: no photo, no model loaded), which the tray runs at start and every 10 minutes.
"""
from __future__ import annotations

import base64
import functools
import ipaddress
import json
import socket
from typing import NamedTuple

import httpx

from . import local_list
from .config import shown_url
from .marks import one_line
from .scan import ReadBack, ReadBackFailed, VisionFn, build_prompt, reply_format

CLOUD, LOCAL = "anthropic", "local"
DEFAULT_URL = "http://127.0.0.1:11434"  # Ollama on this computer
TIMEOUT = 120.0  # seconds: a local model on a home graphics card is slower than the cloud
THINK_TIMEOUT = 300.0  # "think": the model thinks first, which takes longer
# How the local AI reads a photo (NEXTBOX_LOCAL_READ), in the order `nextbox snap try --compare` tries them.
LIST, DIRECT, ROWS, TWO_STEP, THINK = "list", "direct", "rows", "two-step", "think"
STRATEGIES = (LIST, DIRECT, ROWS, TWO_STEP, THINK)
DEFAULT_READ = LIST  # asking it by hand, in these words, read every mark right; the answer is read in code
TASK_CHARS = 60  # a row's task words: enough to keep the model's place, never kept
LIST_TOKENS = 4096  # "list" and call 1 of two-step: a plain list is short; a model that rambles on is cut off here
TAGS_TIMEOUT = 5.0  # doctor's "does it answer?" (GET /api/tags) never waits long

# What Snap (and doctor, and `nextbox snap try`) say when the local AI is set up wrong: one sentence each.
UNKNOWN_AI = "NEXTBOX_AI must be anthropic or local; fix it in .env, then restart Next Box."
UNKNOWN_READ = ("NEXTBOX_LOCAL_READ must be list, two-step, rows, direct or think; fix it in .env (or delete the "
                "line), then restart Next Box.")
HOSTED_REFUSED = ("A hosted Next Box can't reach a local AI on your home network, so Snap is off: delete "
                  "NEXTBOX_AI=local in your host's environment settings, then redeploy.")
NO_MODEL = ("Snap is set to use a local AI but no model is named: set NEXTBOX_LOCAL_VISION_MODEL in .env, "
            "then restart Next Box.")
BAD_URL = ("NEXTBOX_LOCAL_AI_URL must be an http address on this computer or your home network "
           "(like http://127.0.0.1:11434).")
NOT_FOUND = ("Next Box couldn't find {host} on your network (NEXTBOX_LOCAL_AI_URL): is that computer on, "
             "and is the name right?")
ASK_OWNER = "Snap can't read photos on this Next Box yet. Ask your Next Box owner."

# Why reading one photo failed (scan.ReadBackFailed: kept in the scan and the event log, so never the reply).
NOT_RUNNING = "The local AI didn't answer: is Ollama running on that computer?"
TIMED_OUT = "The local AI took longer than {s} seconds to read the photo."
NO_SUCH_MODEL = "The local AI doesn't have the model {model}: run ollama pull {model} on that computer."
BAD_REPLY = "The local AI's answer wasn't a read-back Next Box could use."
ERROR_STATUS = "The local AI answered with an error (status {status})."
UNREACHABLE = "The local AI couldn't be reached ({kind})."

# A home network: loopback, plus the private ranges a router hands out. Not link-local (169.254.x, where cloud
# metadata services live), not carrier-grade NAT, not anything public.
HOME_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7"))


def chosen(settings) -> str:
    """Which AI reads Snap's photos: "anthropic" (the default) or "local"; anything else as typed."""
    return (getattr(settings, "ai", "") or CLOUD).strip().lower()


def uses_local(settings) -> bool:
    return chosen(settings) == LOCAL


def read_strategy(settings) -> str:
    """How the local AI reads a photo (NEXTBOX_LOCAL_READ): one of STRATEGIES, list unless set; else as typed."""
    return (getattr(settings, "local_read", "") or DEFAULT_READ).strip().lower()


def _home_ip(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%")[0])  # an IPv6 zone (fe80::1%eth0) never counts
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in net for net in HOME_NETWORKS if net.version == ip.version)


def _parts(url: str) -> httpx.URL:
    try:
        u = httpx.URL((url or "").strip())
    except Exception:
        raise ValueError(BAD_URL) from None
    if u.scheme not in ("http", "https") or not u.host or u.userinfo or u.query or u.fragment:
        raise ValueError(BAD_URL)
    return u


def resolve(url: str) -> tuple[httpx.URL, str | None]:
    """The local AI's address, checked: http(s) to loopback or a private home-network address, by IP or by a name
    whose every address is one. Returns the address and, for a name, the address it was checked at (which the
    request then connects to, never to a second lookup). A ValueError (BAD_URL, or NOT_FOUND when the name can't
    be looked up) otherwise."""
    u = _parts(url)
    host = u.host
    if host.lower() == "localhost" or _home_ip(host):
        return u, None
    try:
        found = [info[4][0] for info in socket.getaddrinfo(host, u.port or 80, proto=socket.IPPROTO_TCP)]
    except (OSError, UnicodeError):
        found = []
    if not found:  # not (yet) known on this network, e.g. at boot before the router answers: not a wrong address
        raise ValueError(NOT_FOUND.format(host=host[:80]))
    if not all(_home_ip(a) for a in found):
        raise ValueError(BAD_URL)
    return u, found[0].split("%")[0]


def check_url(url: str) -> str:
    """resolve(), as the address without a trailing slash."""
    return str(resolve(url)[0]).rstrip("/")


def _request(url: str, path: str) -> tuple[str, dict, dict]:
    """(where to send it, headers, extensions) for one request to the local AI, pinned to the checked address."""
    u, ip = resolve(url)
    if ip is None:
        return str(u).rstrip("/") + path, {}, {}
    extensions = {"sni_hostname": u.host} if u.scheme == "https" else {}
    return str(u.copy_with(host=ip)).rstrip("/") + path, {"Host": u.netloc.decode()}, extensions


@functools.lru_cache(maxsize=8)
def _checked_once(url: str) -> str:
    """check_url for the "is Snap ready?" questions (every /auth/me), so a name isn't looked up each time.
    Only a good answer is kept: a failure is a ValueError, which lru_cache never keeps, so a name that didn't
    resolve once (at boot, before the router is up) is looked up again next time. Reading a photo always checks
    afresh."""
    return check_url(url)


def setup_problem(settings, *, strategy_too: bool = True) -> str | None:
    """Why Snap can't use the AI NEXTBOX_AI names, in one sentence for the owner, or None when it's set up
    (whether it answers is found out when a photo is read). Only for NEXTBOX_AI other than anthropic: the cloud's
    missing key has its own words (coach.NO_KEY_OWNER). strategy_too=False leaves out NEXTBOX_LOCAL_READ (for
    `snap try --compare`, which tries every way whatever it says)."""
    problem = _where_problem(settings)
    if problem is None and strategy_too and uses_local(settings) and read_strategy(settings) not in STRATEGIES:
        return UNKNOWN_READ
    return problem


def _where_problem(settings) -> str | None:
    which = chosen(settings)
    if which not in (CLOUD, LOCAL):
        return UNKNOWN_AI
    if which == CLOUD:
        return None
    if settings.hosted:
        return HOSTED_REFUSED
    if not (settings.local_vision_model or "").strip():
        return NO_MODEL
    try:
        _checked_once((settings.local_ai_url or DEFAULT_URL).strip())
    except ValueError as exc:
        return str(exc)
    return None


def _inline(schema: dict) -> dict:
    """The reply format's JSON schema with its $refs written out, which every Ollama version's grammar reads."""
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].rsplit("/", 1)[-1]])
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def chat_body(model: str, marks: list[dict] | None, image: bytes, manifest: list[dict], *,
              think: bool = False) -> dict:
    """What POST /api/chat gets for one photo ("direct", and "think" with think=True): build_prompt's text, the
    photo, and the reply format as `format`."""
    return {
        "model": model,
        "stream": False,
        # Thinking models (qwen3.5 has it on by default) are slower and can wander from the reply format; off here
        # unless the "think" way of reading asks for it.
        "think": think,
        "format": _inline(reply_format(marks).model_json_schema()),
        "options": {"temperature": 0},
        "messages": [{"role": "user", "content": build_prompt(marks, manifest), "images": [_b64(image)]}],
    }


def _b64(image: bytes) -> str:
    return base64.standard_b64encode(image).decode()


_TASK = ("The task's printed words on this row, as few as tell it apart (at most 60 characters). Write them before "
         "the mark, so you keep your place down the rows")
# "rows": what the local prompt adds, after build_prompt's own text (the rules aren't repeated or changed).
ROWS_ASK = """
Go down the rows one at a time. For each row, first write its printed task words in "task", then look at that
row's own box (and just beside it) and report its mark. A mark beside another row's box is that row's."""
# "two-step", call 1: build_prompt's text, then this.
LIST_ASK = """
Don't answer in JSON this time: write a plain list. Go down the task rows from top to bottom, one line each: the
row number, the task's printed words, then the mark you see in or beside that row's own box ("empty box" if
there's none) and how sure you are. A mark beside another row's box is that row's. After the rows, write the
code printed after '#', then the handwritten notes (as above, or "no notes"), then what's handwritten after
"Today's win:" (or "no win")."""
# "two-step", call 2: text only (no photo).
CONVERT = """You can't see the photo this time. Below are the instructions that were given for reading a photo of a
to-do label, then what was written down from that photo. Fill in the reply from what was written down,
following the same instructions: one entry per task row it lists, in its order, with the row's task words (in
"task"), its mark and how sure it was (lower the confidence where it wasn't sure). Don't add rows it doesn't
list, and copy its notes and win as written (empty where it says there are none).

THE INSTRUCTIONS:
{prompt}

WHAT WAS WRITTEN DOWN FROM THE PHOTO:
{reading}"""


def rows_schema(marks: list[dict] | None) -> dict:
    """The reply format as Ollama's `format`, with each row's "task" (its printed words) before its "mark", so
    the model writes where it is before what it sees there ("rows", and call 2 of "two-step")."""
    schema = _inline(reply_format(marks).model_json_schema())
    item = schema["properties"]["rows"]["items"]
    props: dict = {}
    for name, value in item["properties"].items():
        if name == "mark":
            props["task"] = {"type": "string", "maxLength": TASK_CHARS, "description": _TASK}
        props[name] = value
    item["properties"] = props
    required = [n for n in item.get("required", []) if n != "task"]
    at = required.index("mark") if "mark" in required else len(required)
    item["required"] = [*required[:at], "task", *required[at:]]
    return schema


def rows_body(model: str, marks: list[dict] | None, image: bytes, manifest: list[dict]) -> dict:
    """"rows": one call, the photo and build_prompt's text (with ROWS_ASK), the reply format with task words."""
    return {**chat_body(model, marks, image, manifest), "format": rows_schema(marks),
            "messages": [{"role": "user", "content": build_prompt(marks, manifest) + ROWS_ASK,
                          "images": [_b64(image)]}]}


def list_body(model: str, marks: list[dict] | None, image: bytes, manifest: list[dict]) -> dict:
    """"two-step", call 1: the photo and build_prompt's text (with LIST_ASK); no format, so it answers in words."""
    return {"model": model, "stream": False, "think": False,
            "options": {"temperature": 0, "num_predict": LIST_TOKENS},
            "messages": [{"role": "user", "content": build_prompt(marks, manifest) + LIST_ASK,
                          "images": [_b64(image)]}]}


def plain_body(model: str, marks: list[dict] | None, image: bytes, manifest: list[dict]) -> dict:
    """"list": one call, the photo and local_list.list_prompt; no format, no thinking, so it answers in words."""
    return {"model": model, "stream": False, "think": False,
            "options": {"temperature": 0, "num_predict": LIST_TOKENS},
            "messages": [{"role": "user", "content": local_list.list_prompt(marks, manifest),
                          "images": [_b64(image)]}]}


def convert_body(model: str, marks: list[dict] | None, manifest: list[dict], reading: str) -> dict:
    """"two-step", call 2: text only (no photo), call 1's list turned into the reply format with task words."""
    return {"model": model, "stream": False, "think": False, "format": rows_schema(marks),
            "options": {"temperature": 0},
            "messages": [{"role": "user",
                          "content": CONVERT.format(prompt=build_prompt(marks, manifest), reading=reading)}]}


def _transport() -> httpx.BaseTransport | None:
    """The real network (None: httpx's own). Tests swap in a stand-in (conftest), so they never reach a real AI."""
    return None


class Reading(NamedTuple):
    """One photo read by the local AI: the ReadBack (marked `local`) and, for "list", "rows" and "two-step", each
    row's task words in the same order (None for the others). The words are for `nextbox snap try`'s screen only."""
    read_back: ReadBack
    tasks: list[str] | None


def _chat(settings, model: str, body: dict, transport, timeout: float, raw: list[str] | None = None) -> str:
    """One POST /api/chat, pinned to the checked address; the reply's text. Never logged. `raw` (`nextbox snap try
    --raw` only) gets the reply's text as it came, even one Next Box can't use."""
    try:  # afresh: the name may point elsewhere now
        where, headers, extensions = _request((settings.local_ai_url or DEFAULT_URL).strip(), "/api/chat")
    except ValueError as exc:
        raise ReadBackFailed(str(exc)) from None
    try:
        with httpx.Client(timeout=timeout, transport=transport or _transport(), follow_redirects=False,
                          trust_env=False) as client:  # never through a proxy: it's on this network
            r = client.post(where, json=body, headers=headers, extensions=extensions)
    except httpx.TimeoutException:
        raise ReadBackFailed(TIMED_OUT.format(s=int(timeout))) from None
    except httpx.ConnectError:
        raise ReadBackFailed(NOT_RUNNING) from None
    except httpx.HTTPError as exc:
        raise ReadBackFailed(UNREACHABLE.format(kind=type(exc).__name__)) from None
    if r.status_code == 404:  # Ollama: model "…" not found, try pulling it first
        raise ReadBackFailed(NO_SUCH_MODEL.format(model=model[:80]))
    if r.status_code != 200:
        raise ReadBackFailed(ERROR_STATUS.format(status=r.status_code))
    try:
        content = r.json()["message"]["content"]
    except Exception:
        raise ReadBackFailed(BAD_REPLY) from None
    if raw is not None and isinstance(content, str):
        raw.append(content)
    if not isinstance(content, str) or not content.strip():
        raise ReadBackFailed(BAD_REPLY)
    return content


def _read_back(content: str, marks: list[dict] | None, with_tasks: bool) -> Reading:
    """The reply's JSON as a ReadBack marked `local`, and (with_tasks) each row's task words, taken out first."""
    try:
        if with_tasks:
            data = json.loads(content)
            tasks = [one_line(r.pop("task", "") if isinstance(r.get("task", ""), str) else "", TASK_CHARS)
                     for r in data["rows"]]
            parsed = reply_format(marks).model_validate(data)  # its errors quote the reply: never shown
        else:
            tasks = None
            parsed = reply_format(marks).model_validate_json(content)
        return Reading(ReadBack.model_validate({**parsed.model_dump(), "local": True}), tasks)
    except Exception:
        raise ReadBackFailed(BAD_REPLY) from None


NO_NOTES, NO_WIN = "no notes", "no win"  # what LIST_ASK has call 1 write when there are none


def _said(content: str, marks: list[dict] | None, manifest: list[dict] | None = None) -> Reading:
    """"list": the answer in words, read in code, as a ReadBack marked `local` and each row's task words."""
    try:
        got = local_list.parse(content, marks, manifest)
    except Exception:  # never expected: parse reads any text. Its words could quote the reply: never shown
        raise ReadBackFailed(BAD_REPLY) from None
    if not got.rows and not got.label_code and not got.shaped:
        raise ReadBackFailed(BAD_REPLY) from None
    return Reading(ReadBack(label_code=got.label_code, rows=got.rows, notes=got.notes, win=got.win, local=True),
                   got.tasks)


def _written(text: str, none_words: str) -> str:
    """`text`, or "" when it's only the words for none (or "none"), however it's capitalised or punctuated."""
    bare = text.strip().strip("\"'.").strip().lower()
    return "" if bare in (none_words, "none") else text


def read(settings, marks: list[dict] | None, image: bytes, manifest: list[dict], *, strategy: str | None = None,
         transport: httpx.BaseTransport | None = None, timeout: float | None = None,
         raw: list[str] | None = None) -> Reading:
    """Read one photo with the local AI, the way NEXTBOX_LOCAL_READ says (or `strategy`, for --compare). Every
    problem is a ReadBackFailed with one plain sentence that never quotes a reply. `raw` (`nextbox snap try --raw`,
    the owner's own screen only) gets each reply's text as it came."""
    chosen_way = strategy or read_strategy(settings)
    problem = (setup_problem(settings, strategy_too=strategy is None) if uses_local(settings) else UNKNOWN_AI)
    if problem:
        raise ReadBackFailed(problem)
    if chosen_way not in STRATEGIES:
        raise ReadBackFailed(UNKNOWN_READ)
    model = (settings.local_vision_model or "").strip()
    wait = timeout if timeout is not None else (THINK_TIMEOUT if chosen_way == THINK else TIMEOUT)
    if chosen_way == LIST and local_list.mark_names(marks) is not None:
        return _said(_chat(settings, model, plain_body(model, marks, image, manifest), transport, wait, raw), marks,
                     manifest)
    if chosen_way in (LIST, TWO_STEP):  # LIST: two of the person's marks would share a name (never a preset's)
        listed = _chat(settings, model, list_body(model, marks, image, manifest), transport, wait, raw)
        content = _chat(settings, model, convert_body(model, marks, manifest, listed), transport, wait, raw)
        got = _read_back(content, marks, with_tasks=True)
        # Call 2 can copy LIST_ASK's "no notes" / "no win" as if they were handwriting: that's nothing written.
        rb = got.read_back
        return got._replace(read_back=rb.model_copy(update={"notes": _written(rb.notes, NO_NOTES),
                                                            "win": _written(rb.win, NO_WIN)}))
    if chosen_way == ROWS:
        return _read_back(_chat(settings, model, rows_body(model, marks, image, manifest), transport, wait, raw),
                          marks, with_tasks=True)
    body = chat_body(model, marks, image, manifest, think=chosen_way == THINK)
    return _read_back(_chat(settings, model, body, transport, wait, raw), marks, with_tasks=False)


def local_vision(settings, marks: list[dict] | None = None, *, transport: httpx.BaseTransport | None = None,
                 timeout: float | None = None) -> VisionFn:
    """Reads one person's photos with the local AI: `marks` are theirs (marks.effective of their prefs), or the
    simple ones. Same signature and same ReadBack as scan.claude_vision (marked `local`; any task words dropped)."""

    def run(image: bytes, media_type: str, manifest: list[dict]) -> ReadBack:
        return read(settings, marks, image, manifest, transport=transport, timeout=timeout).read_back

    return run


def list_models(settings, *, transport: httpx.BaseTransport | None = None) -> list[str]:
    """The models the local AI has (GET /api/tags), for doctor. Raises ValueError (BAD_URL) or httpx errors."""
    where, headers, extensions = _request((settings.local_ai_url or DEFAULT_URL).strip(), "/api/tags")
    with httpx.Client(timeout=TAGS_TIMEOUT, transport=transport or _transport(), follow_redirects=False,
                      trust_env=False) as client:
        r = client.get(where, headers=headers, extensions=extensions)
        r.raise_for_status()
        return [m.get("name") or m.get("model") or "" for m in r.json().get("models", [])]


def has_model(names: list[str], model: str) -> bool:
    """Ollama names "llava" as "llava:latest"."""
    model = model.strip()
    return model in names or (":" not in model and f"{model}:latest" in names)


def describe(settings) -> str:
    """Which AI reads Snap's photos, in words: the first line of `nextbox snap try`."""
    if uses_local(settings):
        return (f"the local AI ({(settings.local_vision_model or '').strip() or 'no model named'} at "
                f"{shown_url(settings.local_ai_url or DEFAULT_URL)})")
    return f"Anthropic's AI in the cloud ({settings.vision_model})"
