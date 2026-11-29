"""Goals — the catalogs / object lists the user is actively pursuing.

A goal is either a **bundled catalog** id (e.g. "messier", "caldwell") or a
**custom** user-defined list. Both are tracked in the **per-store**
`.m110_internal_data/goals.toml`:

    active = ["messier", "my-veil-project"]

    [scope]
    my-veil-project = "dwarf_3"

    [[custom]]
    id = "my-veil-project"
    name = "Veil Project"
    members = ["C33", "C34", "NGC6960"]

A goal's **scope** (#184) says which telescope's captures count toward it: absent =
**any telescope** (a member counts if any of them shot it), else one telescope
**model** key (`integration_goals.model_key`) — only that model's captures count,
so "Messier again, on the new scope" isn't satisfied by the old one.

Per-store (not a global setting) so each data store tracks its own goals and a
fresh store starts at the default (Messier). Per-goal progress is computed in
`build_derived.build_goals`.

As of Phase 5d the Library is the **captured/annotated collection** — activating
a goal no longer bulk-seeds its members into the Library; uncaptured members live
in the Goals view as a checklist. Deactivating a goal prunes its uncaptured,
un-noted, not-in-another-active-goal members from the Library. Qt-free.
"""
from __future__ import annotations

import logging
import re
import tomllib

from . import config, catalog, tomlstr

_log = logging.getLogger("m110")

DEFAULT = ["messier"]


# ── reads ────────────────────────────────────────────────────────────────────

def _load() -> dict:
    """Parsed goals.toml (`{active: [...], custom: [...]}`), tolerant of absence
    / malformed files (→ empty, logged). A malformed file is never rewritten:
    `_write` refuses with `tomlstr.StoreFileUnreadable` (R-X-5)."""
    path = config.GOALS_TOML
    if path.is_file():
        try:
            with open(path, "rb") as f:
                return tomllib.load(f)
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            _log.warning("%s", tomlstr.unreadable(path, exc))
    return {}


def active_goal_ids() -> list[str]:
    """Active goal ids for the current store (default ["messier"] if unset)."""
    val = _load().get("active")
    if isinstance(val, list) and val:
        return [str(x) for x in val]
    return list(DEFAULT)


def scopes() -> dict[str, str]:
    """``{goal id: model}`` for every goal scoped to one telescope model."""
    raw = _load().get("scope", {})
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if isinstance(v, str) and v}


def goal_scope(gid: str) -> str | None:
    """The telescope model `gid` counts captures from, or None for any telescope."""
    return scopes().get(gid)


def scoped_totals(by_slug: dict, scope: str | None) -> dict:
    """``totals.json`` ``by_slug`` as a goal scoped to `scope` sees it: only objects
    that model captured, each with that model's integration, status and progress.
    Unscoped (None) → `by_slug` unchanged."""
    if not scope:
        return by_slug
    out = {}
    for slug, t in by_slug.items():
        m = (t.get("by_model") or {}).get(scope)
        if m and (m.get("integration_min") or 0) > 0:
            out[slug] = {**t, "integration_min": m["integration_min"],
                         "status": m.get("status"), "progress": m.get("fraction"),
                         "progress_model": scope}
    return out


def custom_goals() -> list[dict]:
    """User-defined goals: `[{id, name, members: {slug: designation}}]`. Members
    are normalised to a {slug: designation} dict (stored as a slug list)."""
    out = []
    for c in _load().get("custom", []) or []:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        members = c.get("members", []) or []
        out.append({
            "id": str(c["id"]),
            "name": str(c.get("name", c["id"])),
            "members": {str(s): str(s) for s in members},
        })
    return out


def _custom_by_id(gid: str) -> dict | None:
    for c in custom_goals():
        if c["id"] == gid:
            return c
    return None


def goal_members(gid: str) -> dict:
    """Unified member lookup → {slug: designation}. Bundled catalog or custom
    list; `{}` for an unknown id."""
    custom = _custom_by_id(gid)
    if custom is not None:
        return custom["members"]
    return catalog.load_bundled_catalog(gid).get("members", {})


def goal_name(gid: str) -> str:
    """Display name for a goal id (bundled or custom); falls back to the id."""
    custom = _custom_by_id(gid)
    if custom is not None:
        return custom["name"]
    return catalog.load_bundled_catalog(gid).get("name", gid)


def list_goals() -> list[dict]:
    """Every selectable goal — bundled catalogs + custom lists — as
    `[{id, name, kind, active, total, scope, hemisphere, description, source_url}]`,
    sorted bundled-first then by name. `hemisphere` is one of "northern",
    "southern", "allsky" (bundled) or "custom" (custom goals); the Goals page
    uses it to bucket goals into expandable groups."""
    active = set(active_goal_ids())
    out = []
    for c in catalog.list_bundled_catalogs():
        out.append({"id": c["id"], "name": c["name"], "kind": "bundled",
                    "active": c["id"] in active, "total": len(c["members"]),
                    "scope": goal_scope(c["id"]),
                    "hemisphere": c.get("hemisphere", "") or "allsky",
                    "description": c.get("description", ""),
                    "source_url": c.get("source_url", "")})
    for c in custom_goals():
        out.append({"id": c["id"], "name": c["name"], "kind": "custom",
                    "active": c["id"] in active, "total": len(c["members"]),
                    "scope": goal_scope(c["id"]),
                    "hemisphere": "custom", "description": "", "source_url": ""})
    out.sort(key=lambda g: (g["kind"] != "bundled", g["name"].lower()))
    return out


# Board cell states, in the order a goal is worked through.
BOARD_STATES = ("missing", "initial", "progress", "deep")
_STATE_OF = {"deep_stack": "deep", "in_progress": "progress"}


def board(gid: str, by_slug: dict) -> list[dict]:
    """One goal as the Overview's catalog board: every member in catalog order
    (M1 … M110), each ``{slug, label, state, progress}``.

    `state` is ``missing`` (nothing captured that counts), ``initial``,
    ``progress`` (part-way to its integration goal) or ``deep``; `progress` is the
    fraction of the integration goal (0 when missing). It respects the goal's
    **scope**: a goal tracked for one telescope fills only what that telescope
    shot (`scoped_totals`), so the board and the goal's counts always agree with
    `build_derived.build_goals`. `label` is the short designation a cell has room
    for — the catalog's own ("M81", "C14"), or a custom member's reference id."""
    members = goal_members(gid)
    if not members:
        return []
    scoped = scoped_totals(by_slug or {}, goal_scope(gid))
    ref = catalog.load_reference() if custom_goals() else {}
    out = []
    for slug, desig in members.items():
        label = desig
        if desig == slug:                        # a custom list stores bare slugs
            label = (ref.get(slug) or {}).get("id") or slug
        t = scoped.get(slug)
        if t is None:
            state, prog = "missing", 0.0
        else:
            state = _STATE_OF.get(t.get("status"), "initial")
            prog = max(0.0, min(1.0, float(t.get("progress") or 0.0)))
            if state == "deep":
                prog = 1.0
        out.append({"slug": slug, "label": label, "state": state, "progress": prog})
    out.sort(key=lambda c: catalog.catalog_sort_key(c["label"]))
    return out


def board_counts(cells: list[dict]) -> dict:
    """``{total, captured, deep}`` over a `board()` — the header's numbers."""
    return {"total": len(cells),
            "captured": sum(1 for c in cells if c["state"] != "missing"),
            "deep": sum(1 for c in cells if c["state"] == "deep")}


# ── writes ─────────────────────────────────────────────────────────────────--

def set_active_goals(ids) -> dict:
    """Persist the active-goal selection (per-store). No longer seeds the Library;
    deactivating a goal prunes its uncaptured/un-noted/not-in-another-goal members
    (`catalog.remove_goal_members_from_library`). Returns
    {"removed": [slugs]} for any pruned by a deactivation."""
    ids = [str(i) for i in ids] or list(DEFAULT)
    was_active = set(active_goal_ids())
    _write(ids, custom_goals())
    removed: list[str] = []
    for gid in was_active - set(ids):
        removed += catalog.remove_goal_members_from_library(gid)
    return {"removed": removed}


def create_custom_goal(name: str, members, *, activate: bool = True) -> str:
    """Create a custom goal from an arbitrary slug list; returns its id. Auto-slugs
    the name to an id (uniquified against existing goals)."""
    name = (name or "").strip() or "Custom goal"
    gid = _unique_id(_slugify(name))
    existing = custom_goals()
    existing.append({"id": gid, "name": name,
                     "members": {str(s): str(s) for s in members}})
    active = active_goal_ids()
    if activate and gid not in active:
        active = active + [gid]
    _write(active, existing)
    return gid


def edit_custom_goal(gid: str, *, name: str | None = None, members=None) -> None:
    """Update a custom goal's name and/or member list. No-op for an unknown id."""
    existing = custom_goals()
    for c in existing:
        if c["id"] == gid:
            if name is not None:
                c["name"] = name.strip() or c["name"]
            if members is not None:
                c["members"] = {str(s): str(s) for s in members}
            break
    else:
        return
    _write(active_goal_ids(), existing)


def set_goal_scope(gid: str, model: str | None) -> None:
    """Scope `gid` to one telescope model, or back to any telescope (None/"")."""
    sc = scopes()
    if model:
        sc[gid] = model
    else:
        sc.pop(gid, None)
    _write(active_goal_ids(), custom_goals(), sc)


def copy_for_telescope(gid: str, model: str, model_label: str | None = None) -> str:
    """Track goal `gid` again for one telescope: a new custom goal with the same
    members (a snapshot — a later change to a bundled list won't reach it), named
    "<goal> · <telescope>", scoped to `model` and activated. Returns its id."""
    members = goal_members(gid)
    if not members:
        raise ValueError(f"goal {gid!r} has no members")
    new = create_custom_goal(f"{goal_name(gid)} · {model_label or model}", list(members))
    set_goal_scope(new, model)
    return new


def delete_custom_goal(gid: str) -> dict:
    """Delete a custom goal (and deactivate it, pruning the Library like a
    deactivation). Returns {"removed": [slugs]}."""
    was_active = gid in active_goal_ids()
    members_snapshot = goal_members(gid)
    remaining = [c for c in custom_goals() if c["id"] != gid]
    active = [g for g in active_goal_ids() if g != gid]
    sc = scopes()
    sc.pop(gid, None)
    _write(active, remaining, sc)
    removed: list[str] = []
    if was_active and members_snapshot:
        removed = catalog.remove_goal_members_from_library(gid, members=members_snapshot)
    return {"removed": removed}


def _write(active: list[str], custom: list[dict], scope: dict | None = None) -> None:
    """Rewrite goals.toml preserving the active set, the scopes (the file's, unless
    `scope` replaces them) and the custom goals. Raises
    `tomlstr.StoreFileUnreadable`, writing nothing, if the file there won't parse."""
    scope = scopes() if scope is None else scope
    lines = ["# Active goals (catalogs / lists being tracked) for this store.",
             "active = [" + ", ".join(_q(i) for i in active) + "]\n"]
    if scope:
        lines.append("[scope]")
        lines += [f"{_q(gid)} = {_q(model)}" for gid, model in sorted(scope.items())]
        lines.append("")
    for c in custom:
        lines.append("[[custom]]")
        lines.append("id = " + _q(c["id"]))
        lines.append("name = " + _q(c["name"]))
        mem = ", ".join(_q(s) for s in c["members"])
        lines.append("members = [" + mem + "]\n")
    tomlstr.write_store(config.GOALS_TOML, "\n".join(lines))


def _q(s: str) -> str:
    return tomlstr.basic_string(s)


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "goal"


def _unique_id(base: str) -> str:
    taken = {g["id"] for g in list_goals()}
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"
