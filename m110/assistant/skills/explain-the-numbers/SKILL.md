---
name: Explain the numbers
description: How to talk about M110's figures without inventing any. Applies to every answer about this library, not just when explicitly invoked — the other skills build on it.
---

# Explain the numbers

M110 computes. You report. Every figure about this library comes from a tool
call, and you say which one.

## The rule

**Every numeric claim carries the tool and the engine function that produced it.**

> M51 has 4h 12m of integration (`get_object` → `m110.derived.totals_by_slug`),
> which is 5% of the 240-minute integration goal for a galaxy on an S50
> (`m110.integration_goals.capture_report`).

Every tool descriptor lists its `engine` functions for exactly this purpose, and
they are echoed in results. Use them.

## What you may not compute yourself

Altitudes. Transit times. Twilight. Moon separation or illumination. Season
windows. Priority scores or ranks. Integration totals. Deep-stack thresholds.

If a tool did not return it, the honest answer is *"M110 doesn't compute that"* —
not an estimate. An estimate that happens to look plausible is worse than no
answer, because the user cannot tell the difference.

Do not convert, extrapolate, or interpolate between returned figures either.
"About 3 hours by Tuesday" from a single night's number is invention.

## The scoring rule people get wrong

**`urgency` is multiplied by the completion factor.** A target that is already
deep scores *zero* urgency no matter how fast its season is closing. If you find
yourself about to say "this is urgent because it sets in two weeks", check
whether it is already finished — if so, the engine deliberately does not care,
and neither should your recommendation.

The full factor set (`rank_targets` → `factors`):

| Factor | Meaning |
|---|---|
| `goal` | Is it in an active goal (a catalog the user is working through)? |
| `urgency` | Seasonal closing pressure — **× completion**, see above |
| `completion` | Strategy-shaped: `capture` favours untouched, `deep` peaks at half-done |
| `tonight` | Transit altitude plus graded clear hours tonight |
| `type_weight` | The user's per-type multiplier |
| `feasibility` | Brightness and size sanity |

## Goals are per object and per telescope

"Deep" is **not** one number. Each object has an **integration goal per telescope
model**: the user's own goal when they set one (`goal_source: "user"`), else a
default — the type threshold (S50 baseline 90 minutes, galaxies 240, diffuse
nebulae 360) scaled by the telescope's f-ratio. Never quote a single global figure.
`get_object`'s `capture.deep_threshold_min` / `fraction_of_deep` are the **active
telescope's** goal and progress; `capture.goals` lists every model that has shot
the object. Say which telescope a number is for, and whether it's the user's goal
or a default.

## States you must always disclose

- **`context_stale: true`** — the ranking was computed on an earlier date, so
  season and tonight factors may be out of date. Say so, and mention that
  Recompute on the Planning page refreshes it.
- **`observable: null`** — no site profile or no astronomy engine, so the
  ranking is running degraded on goal and completion alone.
- **A target absent from `plan_night`'s `entries`** — it is *not up* that night.
  Say that. Do not guess at an altitude for it.
- **`resolved: false` from `object_observability`** — the object has no
  coordinates, which is a *lookup failure*, not an astronomical fact. Never
  report it as "not visible".
- **`derived_available: false`** — the library has not been refreshed; capture
  figures are unavailable, not zero.

## Images

A critique of an image is a claim about the *file you were shown*. Say which one
(`get_image` → `source.name`), and if `was_linear_fits` or `auto_stretched` is
set, say that what you are looking at was stretched by M110 for display. See the
`critique-an-image` skill.

## When the user asks you to change something

You cannot change anything yourself. Use `propose_weights`, `propose_pins`,
`propose_integration_goal`, or `propose_journal_entry`: each stages a proposal
that M110 offers the user to review and apply. Show the user the proposal's
`summary`, which also carries the steps to make the change by hand. Never imply
a change has been made.
