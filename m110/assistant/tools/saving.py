"""Tier-1 artifacts — the assistant hands you a new file.

These create, never modify. A field guide the assistant drafts is additive,
regenerable and non-authoritative, so there is no drift problem: a new file
cannot conflict with a store that changed underneath it. That asymmetry is why
artifacts go straight to the outbox while mutations still need a proposal
envelope with a fingerprint.

By default the file is staged for review. With `assistant_direct_save` on, a
field guide skips staging and lands in `Plans/` where the app already lists it.

Direct save keeps the outbox's three guarantees (R-ASSISTANT-PLANNING-4), since
it is the same promise made about a different folder: *a model in a loop can
waste disk; it can't fill it*, and it can only add a file. The numbers differ,
because `Plans/` is where the user keeps their own guides.

* **Size.** One guide is held to `outbox.MAX_BYTES_PER_FILE` on either path.
* **Quota.** Direct save stops adding to `Plans/` once the folder holds
  `PLANS_MAX_FILES` files or `PLANS_MAX_TOTAL_BYTES` (`_plans_has_room`). Past
  that the guide is **staged instead**, under the outbox's own quota, so the
  user's request still lands somewhere and a looping model is bounded twice
  over. `Plans/` is the user's folder too, so the cap is on the folder as a
  whole: nothing here records which guides an assistant wrote, and a ledger
  would be a file a tool modifies. That is also why the cap is its own pair of
  constants, set far above the outbox's: the user's guides count toward it, and
  it is there to stop a loop, not to be met in normal use.
* **Create-only and contained.** `fieldguide.save` opens for exclusive create
  under a single-segment name it builds itself.
"""
from __future__ import annotations

from datetime import date, datetime

from m110 import config, fieldguide
from m110.assistant import outbox
from m110.assistant.registry import ToolError, register
from m110.assistant.store import require_store

SETTING_DIRECT_SAVE = "assistant_direct_save"

# The most `Plans/` may hold for direct save to keep adding to it (the folder as
# a whole, the user's own guides included).
PLANS_MAX_FILES = 2000
PLANS_MAX_TOTAL_BYTES = 512 * 1024 * 1024


def direct_save_enabled() -> bool:
    return bool(config.get_setting(SETTING_DIRECT_SAVE, False))


def _plans_has_room(incoming: int) -> bool:
    """Whether direct save may add `incoming` bytes to `Plans/`: the count
    and total-size limits above, applied to the folder as it stands."""
    used = fieldguide.plans_usage()
    return (used["files"] < PLANS_MAX_FILES
            and used["bytes"] + incoming <= PLANS_MAX_TOTAL_BYTES)


def _parse_day(text: str | None) -> date:
    if not text:
        return date.today()
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ToolError(f"date must be YYYY-MM-DD, got {text!r}") from None


@register(
    name="save_field_guide",
    title="Save a field guide",
    description=(
        "Save an observing plan as a field guide the user keeps. Pass the markdown "
        "from plan_night's field_guide_markdown, or your own write-up for a trip. "
        "By default this is STAGED for the user to accept in M110 (they'll see a "
        "prompt); if they've enabled direct saving it goes straight to their Plans "
        "folder (or is staged after all, once that folder is very full). Either way "
        "it only ever creates a new file — it cannot overwrite or change anything — "
        "and one guide is limited to 2 MB. Instant."
    ),
    params={
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "markdown"],
        "properties": {
            "title": {"type": "string",
                      "description": "Short title, e.g. 'Summer galaxies from the cabin'."},
            "markdown": {"type": "string",
                         "description": ("The guide body in markdown — normally "
                                         "plan_night's field_guide_markdown verbatim.")},
            "date": {"type": "string",
                     "description": ("The night the plan is FOR (YYYY-MM-DD), not "
                                     "today's date. Defaults to today.")},
        },
    },
    cost="instant",
    engine=("m110.fieldguide.save", "m110.assistant.outbox.write"),
)
def save_field_guide(title: str, markdown: str, date: str | None = None) -> dict:
    require_store()
    if not markdown.strip():
        raise ToolError("markdown must not be empty.")
    day = _parse_day(date)
    size = len(markdown.encode("utf-8"))
    if size > outbox.MAX_BYTES_PER_FILE:
        raise ToolError(
            f"That guide is {size:,} bytes; one saved plan is limited to "
            f"{outbox.MAX_BYTES_PER_FILE:,}. Shorten it, or split it into one guide "
            "per night.")

    direct = direct_save_enabled()
    full = direct and not _plans_has_room(size)
    if direct and not full:
        path = fieldguide.save(day, title, markdown)
        return {
            "saved": True,
            "staged": False,
            "name": path.name,
            "location": "Plans",
            "message": (f"Saved to the user's Plans folder as {path.name}. It's "
                        "listed under Saved field guides on the Planning page."),
        }

    stem = f"{day.isoformat()}_{outbox.safe_name(title, default='plan')}"
    try:
        path = outbox.write(f"{stem}.md", markdown, kind="artifact")
    except outbox.OutboxError as exc:
        raise ToolError(
            f"The plan was not saved ({exc}). Give the user the markdown in the "
            "chat instead.") from exc
    if full:
        note = (f"Staged as {path.name} instead of saved directly: the user's Plans "
                f"folder already holds {PLANS_MAX_FILES} files or "
                f"{PLANS_MAX_TOTAL_BYTES // (1024 * 1024)} MB, the most direct "
                "saving will add to. M110 will show them a prompt to accept it — "
                "tell them, and that clearing out old plans turns direct saving "
                "back on.")
    else:
        note = (f"Staged as {path.name}. M110 will show the user a prompt to "
                "accept it into their Plans folder — tell them to look for the "
                "assistant banner in the app. Nothing was changed in their "
                "library.")
    return {
        "saved": False,
        "staged": True,
        "name": path.name,
        "location": "assistant outbox",
        "message": note,
        "outbox": outbox.usage(),
    }


@register(
    name="list_pending",
    title="List pending items",
    description=(
        "What you've handed the user that they haven't accepted yet — staged plans "
        "and proposed changes. Useful before offering to save something again, and "
        "to remind them there's something waiting. Instant. Read-only."
    ),
    params={"type": "object", "additionalProperties": False, "properties": {}},
    cost="instant",
    engine=("m110.assistant.outbox.items",),
)
def list_pending() -> dict:
    require_store()
    rows = [{"name": i.name, "kind": i.kind, "title": i.title,
             "action": i.action or None, "target": i.target or None,
             "created": i.created}
            for i in outbox.items()]
    return {
        "count": len(rows),
        "items": rows,
        "usage": outbox.usage(),
        "note": ("These are waiting for the user to accept or discard in M110. "
                 "You cannot apply them yourself." if rows else
                 "Nothing pending."),
    }
