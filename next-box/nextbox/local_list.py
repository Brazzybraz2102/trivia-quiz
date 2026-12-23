"""The "list" way of reading a photo with a local AI (NEXTBOX_LOCAL_READ=list, the default; SPEC §8.8).

On the owner's PC a small model (qwen3.5:9b) asked in a plain chat "for each task row, tell me the task name and the
mark in its box: check mark, X, arrow, empty, or no box" read every mark right, while every way that asked it for
JSON (or turned its words into JSON with a second call) got the marks wrong and said it was sure. So "list" asks
one question with the photo, in those words, and reads the answer here, in code: no `format`, no second AI call.

- `list_prompt`: what the model is asked. The rules build_prompt gives the cloud where they still apply (the code
  after '#', the handwritten notes word for word with [unclear] and "[ ] ", the win, never handwriting in a mark),
  the person's marks in the words build_prompt uses for them (`scan._looks`), each with a short name to answer
  with (`mark_names`), and the ticket's rows when it's known (`scan.manifest_listing`). The answer's shape: one
  line "task words | mark" per row, then CODE:, WIN: and NOTES: lines.
- `parse`: the answer, read tolerantly: "|" lines and markdown tables, numbered or bulleted lines with →, -, :
  or — between the task and its mark, bold and italics; the LAST complete block of rows when the model wrote its
  list again ("Wait — let's re-examine"). A mark's words map to the person's own mark in code (`which`), so custom
  marks work too. "no box" rows (a calendar event) and the label's key are left out. With the ticket known, rows
  line up with its manifest by their words; otherwise by a printed number or the model's own list numbers, so a
  line it can't read never moves the rows after it (`_number`). The model says nothing about how sure
  it is: a clear mark is CLEAR sure, a mark found inside other words LIKELY, anything else UNSURE (a "note" with
  the kind of mark, which changes nothing). Local readings wait for the person whatever they say (scan._match).

Nothing here logs, keeps or quotes the reply: a reply with no rows, no code and none of the CODE/WIN/NOTES lines is
`local_ai.BAD_REPLY`, raised by the caller.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from . import marks as mark_styles
from .scan import NOT_THEIRS, NOTE_CHARS, RowMark, _looks, manifest_listing

CLEAR, LIKELY, UNSURE = 0.8, 0.6, 0.4  # how sure a parsed mark is: one of the words / inside other words / anything else
TASK_CHARS = 60  # a row's task words, for `nextbox snap try` only: never kept
NO_NOTES, NO_WIN = "no notes", "no win"

# How the answer may name each kind of mark: the name the prompt gives it first, then what a model also writes.
_CHECK = ("check mark", "check", "checkmark", "check-mark", "checked", "tick", "ticked", "tick mark", "checked box",
          "✓", "✔", "√", "☑", "✅", "v")
_CROSS = ("x", "✗", "✘", "×", "cross", "an x", "x mark", "crossed", "☒", "❌", "✕", "✖")
_ARROW = ("arrow", "→", "->", "➔", "➜", "➡", "➡️", "=>", "right arrow", "arrow right", "arrow pointing right",
          "arrow pointing at the box", "arrow pointing to the box", "arrow pointing at it", "forward arrow")
_STRUCK = ("struck through", "struck", "strike", "strikethrough", "strike-through", "struck out", "line through",
           "line through the task", "crossed out", "scratched out", "strikeout", "line struck through the task")
# Symbols a person can pick (marks.PICKER) or type, by the name the prompt gives them and the words that mean them.
_NAMED = [
    (set("✓✔√"), _CHECK),
    (set("✗✘×xX"), _CROSS),
    ({"→", "->", "➔", "➜"}, _ARROW),
    ({">"}, (">", "arrow head", "arrowhead", "chevron", "›", "greater than")),
    ({"<"}, ("<", "‹", "less than")),
    ({"/"}, ("slash", "/", "diagonal line", "diagonal", "single slash", "\\")),
    ({"•"}, ("dot", "•", "●", "filled", "filled in", "filled dot", "filled box", "full", "solid")),
    ({"●"}, ("filled", "●", "•", "filled in", "filled box", "filled dot", "full", "solid", "dot")),
    ({"◐"}, ("half filled", "half-filled", "half", "half full", "◐", "half filled box", "half shaded")),
    ({"○", "O", "o", "0"}, ("circle", "○", "circled", "o", "0", "ring")),
    ({"★"}, ("star", "★", "☆")),
    ({"!"}, ("!", "exclamation mark", "exclamation point", "exclamation")),
    ({"?"}, ("?", "question mark", "question")),
    ({"-", "–", "—"}, ("dash", "-", "–", "—", "hyphen", "line", "short line")),
]
_EMPTY = ("empty", "empty box", "blank", "blank box", "nothing", "none", "no mark", "unmarked", "unchecked",
          "not checked", "not ticked", "open", "open box", "☐", "□", "[ ]", "[]", "clear", "no marks", "empty checkbox")
_NO_BOX = re.compile(r"\bno\s*(?:check\s*)?box(?:es)?\b|\bwithout (?:a )?(?:check)?box\b|\bno checkbox\b|^n/?a$")
_NEGATED = re.compile(r"\b(?:not|isn't|is not|un)\s*(?:checked|ticked|marked)\b")
_DIRECTION = re.compile(r"\b(up|down|left|upward|downward|backward|curved|circular)(?:s)?(?:\s+|-)(?:pointing\s+)?"
                        r"arrow\b|\barrow\s+(?:pointing\s+)?(up|down|left|upward|downward|back)\b|([↑↓←↖↗↘↙⬆⬇⬅↩↪])")
_ARROW_KIND = {"↑": "up", "⬆": "up", "↓": "down", "⬇": "down", "←": "left", "⬅": "left"}
# Words that hedge or deny a mark found inside other words: then it's unclear, never a mark (check 4).
_HEDGES = {"not", "no", "isn't", "isnt", "never", "without", "maybe", "perhaps", "possibly", "probably", "might",
           "could", "seems", "seem", "appears", "looks like", "faint", "faintly", "partial", "partially", "half",
           "unclear", "unsure", "not sure", "hard to", "light", "lightly", "shaped", "like a", "almost", "kind of",
           "sort of", "smudge", "smudged", "uncertain", "either", "or"}


def _name(m: dict) -> str:
    """The short name the answer uses for one of the person's marks ("check mark", "X", "arrow", "D"...)."""
    symbol = mark_styles.one_line(m.get("symbol") or "", mark_styles.MAX_SYMBOL)
    if not symbol:
        return "struck through"
    for symbols, words in _NAMED:
        if symbol in symbols:
            return "X" if words is _CROSS else words[0]
    return symbol


def _aliases(m: dict) -> set[str]:
    symbol = mark_styles.one_line(m.get("symbol") or "", mark_styles.MAX_SYMBOL)
    found = {_name(m).lower()}
    if symbol:
        found.add(symbol.lower())
        for symbols, words in _NAMED:
            if symbol in symbols:
                found.update(w.lower() for w in words)
        if symbol.isalpha() and len(symbol) == 1:
            found.update({f"letter {symbol.lower()}", f"the letter {symbol.lower()}"})
    if m.get("look") == "strike" or not symbol:
        found.update(_STRUCK)
    return found


def mark_names(marks: list[dict] | None) -> list[str] | None:
    """The name of each of the person's marks, in their order, or None when two would read the same (then Snap
    reads their photos the two-step way)."""
    marks = marks or mark_styles.PRESETS[mark_styles.DEFAULT_STYLE]["marks"]
    names = [_name(m) for m in marks]
    return names if len({n.lower() for n in names}) == len(names) else None


def _alias_map(marks: list[dict]) -> dict[str, int]:
    """Every word for a mark -> its index in `marks`. A word two marks share is left out (it can't say which)."""
    seen: dict[str, set[int]] = {}
    for i, m in enumerate(marks):
        for word in _aliases(m):
            seen.setdefault(word, set()).add(i)
    return {w: next(iter(i)) for w, i in seen.items() if len(i) == 1}


_ASK = """This photo shows a label with a printed to-do list, maybe stuck in a notebook. For each task row, from top
to bottom, tell me the task name and the mark in its box at the right. Write one line per row, like this:
task name | mark
The mark is exactly one of these:
{choices}
- empty: the box has no mark
- no box: the row has no box (like a calendar event, or the SCHEDULE at the top)
- other: <the kind of mark, in 1 to 3 words>, for any other mark (like "other: up arrow" or "other: circle")
A mark drawn next to the box counts as that box's mark, like an arrow pointing at the box. Never copy handwritten
words into a mark. When a small row number is printed next to or under a box, add it at the end: task name | mark | 3
Leave out the key that shows what each mark means (like "✓ done → move ✗ drop"), the "Also waiting" or
"Not today" line at the bottom and the small "tiny steps" boxes on a "just one
thing" card.{manifest_hint}

After the rows, write these three lines:
CODE: the code printed after '#' along the bottom edge of the label, left or right (like 260930-X5C8), or none
WIN: what's handwritten after "Today's win:" on the label, or none
NOTES: none, or the handwritten notes that aren't part of the printed label (on the facing page or around the
label) on the lines below, word for word: keep the person's own words, line breaks and lists, write [unclear] for
a word you can't read, and don't add anything. A small box drawn by hand at the start of a note line is a to-do:
write it as "[ ] " (or "[x] " if the box is ticked).
Write nothing else."""


def list_prompt(marks: list[dict] | None, manifest: list[dict]) -> str:
    """What "list" asks the local AI, with the person's marks and, when the ticket is known, its rows."""
    marks = marks or mark_styles.PRESETS[mark_styles.DEFAULT_STYLE]["marks"]
    names = mark_names(marks) or [_name(m) for m in marks]
    choices = "\n".join(f"- {n}: {_looks(m)}" for n, m in zip(names, marks))
    hint = ""
    if manifest:
        hint = "\nThe rows with a box should be these, in this order:\n" + manifest_listing(manifest)
    return _ASK.format(choices=choices, manifest_hint=hint)


class Parsed(NamedTuple):
    """What the answer said: the ReadBack's parts (rows numbered as the manifest numbers them) and each row's task
    words, in the same order (for `nextbox snap try` only)."""
    rows: list[RowMark]
    tasks: list[str]
    label_code: str | None
    notes: str
    win: str
    shaped: bool  # it had a CODE:, WIN: or NOTES: line: an answer in the asked-for shape, even with no rows


class _Read(NamedTuple):
    kind: str  # "mark" (one of theirs), "none" (empty box), "nobox" (not a task row), "other"
    index: int  # which of their marks, for "mark"
    confidence: float
    note: str


_MARKDOWN = re.compile(r"[*_`]+")
_QUOTES = "\"'“”‘’«»"


def _clean(text: str) -> str:
    text = _MARKDOWN.sub("", text or "").strip()
    return text.strip(_QUOTES + " ").rstrip(".,;").strip(_QUOTES + " ")


def _kind_words(text: str) -> str:
    """The kind of an odd mark, for RowMark.note: a few words, never more (a mark is never handwriting)."""
    words = mark_styles.one_line(_clean(text)).split()
    return " ".join(words[:5])[:NOTE_CHARS]


def classify(text: str, aliases: dict[str, int]) -> _Read:
    """One mark's words -> which of the person's marks (or empty box, no box, other)."""
    raw = _clean(text).lower()
    raw = re.sub(r"^(?:a|an|the)\s+", "", raw)
    bare = re.sub(r"\s*\([^)]*\)", "", raw).strip()  # "X (a cross)" -> "x"
    if re.match(r"^other\b", bare):
        return _Read("other", 0, UNSURE, _kind_words(re.sub(r"^other\s*[:\-–—]?\s*", "", raw)))
    for candidate in (raw, bare):
        if candidate in aliases:
            return _Read("mark", aliases[candidate], CLEAR, "")
    for candidate in (raw, bare):
        if candidate in _EMPTY:
            return _Read("none", 0, CLEAR, "")
    if _NO_BOX.search(raw):
        return _Read("nobox", 0, CLEAR, "")
    text2 = _NEGATED.sub(" empty ", raw)
    direction = _DIRECTION.search(text2)
    text2 = _DIRECTION.sub(" ", text2)
    found = set()
    for word, i in aliases.items():
        pattern = rf"(?<![\w]){re.escape(word)}(?![\w])" if word[:1].isalnum() else re.escape(word)
        if re.search(pattern, text2):
            found.add(i)
    if len(found) == 1:
        # "not crossed", "maybe a check", "x?", "faint tick", "v-shaped tick": hedged or negated, so unclear.
        own = {w for w, i in aliases.items()}
        if any(re.search(rf"(?<![\w]){re.escape(w)}(?![\w])", text2) for w in _HEDGES - own) or (
                "?" in text2 and "?" not in own):
            return _Read("other", 0, UNSURE, "unclear")
        return _Read("mark", found.pop(), LIKELY, "")
    if len(found) > 1:
        return _Read("other", 0, UNSURE, "unclear")
    if any(re.search(rf"(?<![\w]){re.escape(w)}(?![\w])", text2) for w in _EMPTY if w[:1].isalnum()):
        return _Read("none", 0, LIKELY, "")
    if direction:
        way = direction.group(1) or direction.group(2) or _ARROW_KIND.get(direction.group(3) or "", "odd")
        return _Read("other", 0, UNSURE, f"{way.rstrip('s')} arrow"[:NOTE_CHARS])
    return _Read("other", 0, UNSURE, _kind_words(raw))


_FENCE = re.compile(r"^`{3,}")
# "NOTES:", never "Note:" (the model's own remark: "Note: the photo is a bit blurry").
_HEAD = re.compile(r"^(?:ticket\s+|label\s+|handwritten\s+)?(code|win|today'?s win|notes)\s*[:=]\s*(.*)$", re.I)
# A line the model adds after the notes: its own words, never the person's handwriting.
_CHATTER = re.compile(r"^\(?(?:note\b|n\.?b\.?\b|i hope|hope (?:this|that)|let me know|feel free|if you (?:need|have|"
                      r"want|would|'d)|is there anything|i(?:'ve| have) (?:read|listed|transcribed|written))", re.I)
_TABLE_RULE = re.compile(r"^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?$")
_MARKER = re.compile(r"^(?:[-*•+]\s+|(\d{1,2})[.)]\s+|row\s+(\d{1,2})\s*[:.)\-–—]\s*)", re.I)
_HEADER_WORDS = {"task", "task name", "tasks", "name", "mark", "marks", "row", "#", "no", "no.", "box", "status",
                 "the mark", "task words", "item", "number", "n", "what", "mark in box", "kind"}
_SEPARATORS = ("→", "->", "—", "–", " - ", ":", "=")
_CODE = re.compile(r"#?\s*(\d{6})\s*[-‐-―_ ]?\s*([A-Za-z0-9]{4})(?![A-Za-z0-9])")
_NONE_WORDS = {"none", "no", "n/a", "na", "unreadable", "unknown", "not visible", "can't read", "cannot read",
               "not readable", "-", "", "null", "no code", "nothing", "unclear", "illegible", "not legible", "blurry",
               "missing", "not found", "not shown", "none visible", "unsure", "?", "[unclear]"}
# What "none" can look like after WIN: or NOTES: ("(none)", "[nothing written]").
_NONE_WRITTEN = {"none", "no", "nothing", "n/a", "", "nothing written", "none written", "not written",
                 "nothing handwritten", "no handwriting", "none visible", "nothing visible"}


def _bare(text: str) -> str:
    return _clean(text).strip("()[]{} ").strip(_QUOTES + " .").lower()


def _code(value: str) -> str | None:
    value = _clean(value).strip("()[]{} ")
    found = _CODE.search(value)
    if found:
        return f"{found.group(1)}-{found.group(2).upper()}"
    if value.lower() in _NONE_WORDS or " " in value or len(value) > 16:
        return None
    return value.lstrip("#") or None


def _written(text: str, none_words: str) -> str:
    """`text`, or "" when it's only the words for none, however it's capitalised or punctuated."""
    bare = _bare(text)
    return "" if bare in _NONE_WRITTEN or bare == none_words else text.strip()


_TASK_HEAD = ("task", "task name", "tasks", "name", "task words", "item", "what")
_MARK_HEAD = ("mark", "marks", "status", "the mark", "mark in box", "box", "kind", "mark in its box")
_NUMBER_HEAD = ("#", "row", "no", "no.", "number", "row number", "n", "row #", "row no", "row no.")
_NUMBER = re.compile(r"#?\d{1,2}[.)]?")
_OTHER_SAID = re.compile(r"^(.*?)\s*(?:→|->|—|–| - |:|=)\s*(other\s*:.*)$", re.I)
# A row of the label's key ("✓ done | check mark", "→ move | arrow"): a mark and what it means, never a task.
_LEGEND_WORDS = {"done", "move", "moved", "drop", "dropped", "delete", "deleted", "tomorrow", "note", "noted",
                 "finish", "finished", "skip", "means", "is", "to", "it", "for", "key", "legend"}


def _listed(text: str) -> int | None:
    text = _clean(text)
    return int(text.strip("#.)")) if _NUMBER.fullmatch(text) else None


def _mark_cell(cells: list[str], aliases: dict[str, int]) -> int:
    """Which cell after the task is the mark: the first that clearly is one ("Fix X-ray | billing | ✓"), else the
    second, as asked."""
    for i in range(1, len(cells)):
        if _NUMBER.fullmatch(_clean(cells[i])):
            continue
        read = classify(cells[i], aliases)
        if read.kind != "other" and read.confidence == CLEAR:
            return i
    return 1


def _row_line(line: str, pending: str | None, header: dict | None, aliases: dict[str, int]):
    """One line as (task words, mark words, printed row number or None, its list number or None, bare, from the
    line before), ("task", words, list number) for a list item with only task words (its mark may be on the next
    line), or None for anything else. `bare`: "arrow" or "plain" for a line with no "|" and no list marker, only a
    separator between two parts (a row only if its mark is clearly one), else ""."""
    if "|" in line:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header:
            def cell(key: str) -> str:
                at = header.get(key)
                return cells[at] if at is not None and at < len(cells) else ""
            if not cell("mark"):
                return None
            return (cell("task"), cell("mark"), None, _listed(cell("number")), "", False)
        number = listed = None
        if cells and _listed(cells[0]) is not None:
            listed = _listed(cells[0])
            cells = cells[1:]
        if len(cells) < 2:
            return None
        marker = _MARKER.match(cells[0])
        if marker:  # "1. Team standup | X" or "Row 1: Team standup | X"
            listed = int(marker.group(1) or marker.group(2)) if (marker.group(1) or marker.group(2)) else listed
            cells[0] = cells[0][marker.end():]
        at = _mark_cell(cells, aliases)
        if not _clean(cells[at]):
            return None
        if len(cells) > at + 1 and re.fullmatch(r"#?\d{1,2}", _clean(cells[at + 1])):
            number = int(_clean(cells[at + 1]).lstrip("#"))
        return (" | ".join(cells[:at]), cells[at], number, listed, "", False)
    marker = _MARKER.match(line)
    body = line[marker.end():] if marker else line
    listed = int(marker.group(1) or marker.group(2)) if marker and (marker.group(1) or marker.group(2)) else None
    body = _MARKDOWN.sub("", body).strip()
    other = _OTHER_SAID.match(body)
    for sep in _SEPARATORS:
        if sep not in body:
            continue
        if other:  # "Pay water bill: other: up arrow"
            task, mark = other.group(1), other.group(2)
        else:
            task, _, mark = body.rpartition(sep)  # the last one: "Move → garage → empty" is an empty box
        task, mark = task.strip(), mark.strip()
        if sep in ("→", "->"):
            if not mark and task.endswith(("→", "->")):  # "Send invoice → →": the mark is an arrow
                mark = "→"
            task = re.sub(r"(?:\s*(?:→|->))+$", "", task).strip()
        if not mark:
            continue
        from_pending = False
        if _clean(task).lower() in ("mark", "status", "box", "the mark") and pending is not None:
            task, from_pending = pending, True  # "1. Team standup" then "   Mark: ✓"
        if not task:
            continue
        bare = "" if marker or from_pending else ("arrow" if sep in ("→", "->") else "plain")
        return (task, mark, None, listed, bare, from_pending)
    if marker:
        return "task", body, listed
    return None


def _legend(task: str, aliases: dict[str, int], words: set[str]) -> bool:
    """A row of the label's key: one of the marks and what it means ("✓ done"), nothing else."""
    text = _clean(task).lower()
    found = False
    for alias in sorted(aliases, key=len, reverse=True):
        pattern = rf"(?<![\w]){re.escape(alias)}(?![\w])" if alias[:1].isalnum() else re.escape(alias)
        text, n = re.subn(pattern, " ", text)
        found = found or n > 0
    rest = re.findall(r"[\w']+", text)
    return found and bool(rest) and all(w in words for w in rest)


_STOP = {"a", "an", "the", "to", "and", "of", "for", "on", "in", "at", "my", "with"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _STOP}


def _best(task: str, manifest: list[dict], where) -> int | None:
    """The manifest row whose words are most like the task's (more than half of the shorter one's), or None."""
    mine, best, score = _words(task), None, 0.5
    for j in where:
        theirs = _words(manifest[j].get("content", ""))
        if mine and theirs:
            alike = len(mine & theirs) / min(len(mine), len(theirs))
            if alike > score:
                best, score = j, alike
    return best


def _line_up(tasks: list[str], manifest: list[dict]) -> list[int | None]:
    """Each task row's number on the ticket, by its words, in order. A row whose words match none takes the one
    free row between its neighbours when as many rows are free there as were read there; otherwise None. All None
    when no words match at all (then the words say nothing about which row is which)."""
    got: list[int | None] = [None] * len(tasks)
    anchors: list[tuple[int, int]] = []
    last = -1
    for i, task in enumerate(tasks):
        j = _best(task, manifest, range(last + 1, len(manifest)))
        if j is not None:
            got[i], last = j, j
            anchors.append((i, j))
        else:  # a row read again after its list ("Wait, row 3 looks wrong… 3. C → empty")
            got[i] = _best(task, manifest, range(len(manifest)))
    if not any(j is not None for j in got):
        return [None] * len(tasks)
    taken = {j for j in got if j is not None}
    edges = [(-1, -1), *anchors, (len(tasks), len(manifest))]
    for (i0, j0), (i1, j1) in zip(edges, edges[1:]):
        unread = [i for i in range(i0 + 1, i1) if got[i] is None]
        free = [j for j in range(j0 + 1, j1) if j not in taken]
        if len(unread) == len(free):
            for i, j in zip(unread, free):
                got[i] = j
    return [manifest[j]["row"] if j is not None else None for j in got]


def _number(chosen: list, manifest: list[dict] | None) -> list[int | None]:
    """Each row's number on the ticket (None for a row with no box, or one that can't be placed). With the ticket
    known: by the rows' words. Otherwise: a number printed by the box, or the model's own list number less the rows
    with no box it listed before it, or the one after the row before (never a number printed by another row)."""
    boxed = [i for i, e in enumerate(chosen) if e[1].kind != "nobox"]
    skipped = [e[3] for e in chosen if e[1].kind == "nobox" and e[3] is not None]
    printed = {e[2] for e in chosen if e[2]}
    out: list[int | None] = [None] * len(chosen)
    previous = 0
    for i in boxed:
        _task, _read, number, listed = chosen[i]
        if number:
            row = number
        elif listed is not None:
            row = max(1, listed - sum(1 for s in skipped if s < listed))
        else:
            row = previous + 1
            while row in printed:
                row += 1
        out[i] = previous = row
    if manifest:
        lined = _line_up([chosen[i][0] for i in boxed], manifest)
        if any(r is not None for r in lined):
            for i, row in zip(boxed, lined):
                out[i] = row
    return out


def parse(reply: str, marks: list[dict] | None, manifest: list[dict] | None = None) -> Parsed:
    """The answer to list_prompt -> rows (numbered as the ticket's manifest numbers them), task words, code, notes,
    win. `manifest`: the ticket's rows, when it's known (rows are then lined up with them by their words). Never
    raises on any text; never logs or keeps it."""
    marks = marks or mark_styles.PRESETS[mark_styles.DEFAULT_STYLE]["marks"]
    aliases = _alias_map(marks)
    legend_words = _LEGEND_WORDS | {w for m in marks for w in re.findall(r"[\w']+", (m.get("meaning") or "").lower())}
    blocks: list[list] = []
    block: list = []
    ended_with_rows = False
    code: str | None = None
    loose_code: str | None = None  # code-shaped words on a line that's no row and no notes
    win, notes_lines = "", []
    in_notes, shaped = False, False
    pending: str | None = None
    pending_listed: int | None = None
    header: dict | None = None
    last_listed = 0

    def close():
        nonlocal block, header, last_listed
        if block:
            blocks.append(block)
        block, header, last_listed = [], None, 0

    for raw_line in (reply or "").splitlines():
        line = raw_line.strip()
        if _FENCE.match(line):
            continue
        head = _HEAD.match(_MARKDOWN.sub("", line).strip().lstrip("#").strip())
        if head and "|" not in line:
            close()
            shaped, ended_with_rows, pending = True, False, None
            what, value = head.group(1).lower(), head.group(2)
            if what == "code":
                code, in_notes = _code(value), False
            elif "win" in what:
                win, in_notes = _written(value, NO_WIN), False
            else:
                first = _written(value, NO_NOTES)
                notes_lines = [first] if first else []
                in_notes = bool(first) or not _clean(value)
            continue
        if in_notes:
            if not _CHATTER.match(_MARKDOWN.sub("", line).strip()):
                notes_lines.append(raw_line.rstrip())
                continue
            in_notes = False  # "I hope this helps!", "Note: row 2 was faint": the model's words, never kept
            continue
        if not line:
            continue
        if _TABLE_RULE.match(line):
            continue
        if "|" in line:
            cells = [_clean(c).lower() for c in line.strip().strip("|").split("|")]
            task_at = next((i for i, c in enumerate(cells) if c in _TASK_HEAD), None)
            if task_at is not None or (all(c in _HEADER_WORDS for c in cells if c) and any(cells)):
                close()  # a header ("| Task | Mark | Notes |"), never a row
                mark_at = next((i for i, c in enumerate(cells) if c in _MARK_HEAD and i != task_at), None)
                number_at = next((i for i, c in enumerate(cells) if c in _NUMBER_HEAD), None)
                header = ({"task": task_at, "mark": mark_at, "number": number_at}
                          if task_at is not None and mark_at is not None else None)
                continue
        got = _row_line(line, pending, header, aliases)
        if got is None:
            pending = None
            ended_with_rows = False
            loose_code = line if _CODE.search(line) else loose_code
            continue
        if len(got) == 3:  # ("task", words, list number)
            pending, pending_listed = _clean(got[1]), got[2]
            if got[2] is not None and got[2] <= last_listed and got[2] == 1:
                close()
            if got[2] is not None:
                last_listed = got[2]
            continue
        task, mark, number, listed, bare, from_pending = got
        task = _MARKDOWN.sub("", task).strip()
        read = classify(mark, aliases)
        said_other = re.match(r"^other\b", _clean(mark).lower()) or _DIRECTION.search(mark.lower())
        prose = ((bare == "arrow" and read.kind == "other" and not said_other)  # "Wait → let's look again"
                 or (bare == "plain" and not said_other and (read.kind == "other" or read.confidence != CLEAR
                                                            or _clean(task).lower() in _HEADER_WORDS)))
        if prose:
            pending = None
            ended_with_rows = False
            loose_code = line if _CODE.search(line) else loose_code
            continue
        if _legend(task, aliases, legend_words):
            read = _Read("nobox", 0, CLEAR, "")  # the label's key: no box, never a task
        if from_pending:
            listed = pending_listed  # its list number came on the line before
        elif listed is not None:
            if listed == 1 and last_listed >= 1:
                close()  # its list again, from the top
            last_listed = listed
        elif len(block) >= 2 and task and _clean(task).lower() == _clean(block[0][0]).lower():
            close()  # the same rows again
        block.append((task, read, number, listed))
        pending = None
        ended_with_rows = True
    if block:
        blocks.append(block)
    chosen: list = []
    if blocks:
        chosen = blocks[-1]
        # Cut off part way through its last list (it ran out of words): the one before is the complete one.
        if ended_with_rows and len(blocks) > 1 and len(chosen) < len(blocks[-2]):
            chosen = blocks[-2]
    # A row read twice (its list, then "3. C → empty" again): its last reading.
    final: dict[int, tuple] = {}
    for (task, read, _number_, _listed_), row in zip(chosen, _number(chosen, manifest)):
        if read.kind != "nobox" and row is not None:
            final[row] = (task, read)
    rows: list[RowMark] = []
    tasks: list[str] = []
    simple = mark_styles.is_simple(marks)
    for row in sorted(final):
        task, read = final[row]
        if read.kind == "mark":
            own = marks[read.index]
            rows.append(RowMark(row=row, mark=own["action"], which=0 if simple else read.index + 1,
                                confidence=read.confidence))
        elif read.kind == "none":
            rows.append(RowMark(row=row, mark="none", confidence=read.confidence))
        else:  # an odd or unclear mark: never one of theirs (scan.NOT_THEIRS), so it changes nothing
            rows.append(RowMark(row=row, mark="note", which=0 if simple else NOT_THEIRS, confidence=read.confidence,
                                note=read.note))
        tasks.append(mark_styles.one_line(task, TASK_CHARS))
    if code is None and rows and loose_code:  # no CODE line: code-shaped words outside its rows and notes
        found = list(_CODE.finditer(loose_code))
        if found and re.search(r"\d{6}\s*[-‐-―]", found[-1].group(0)):
            code = f"{found[-1].group(1)}-{found[-1].group(2).upper()}"
    notes = "\n".join(notes_lines).strip("\n")
    return Parsed(rows, tasks, code, _written(notes, NO_NOTES) if notes else "", win, shaped)
