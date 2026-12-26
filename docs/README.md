# M110 — User Guide

**M110 is a photo library for your smart telescope** — a desktop app that turns a
growing pile of Seestar or DwarfLab captures into an organized deep-sky library:
catalog, capture tracking, ingest, Siril processing-prep, session planning,
publishing, and backup. *Lightroom for smart telescopes.*

This guide covers what you need to use M110 day to day. It's deliberately short;
each page links to the next.

## Contents

1. [Getting started](#getting-started) — install, first launch, your data folder
2. [Getting around](#getting-around) — the navigation rail, menus, and updates
3. **[Ingest & the library layout](ingest.md)** — how captures come in, and where they land on disk
4. **[The library & object metadata](library.md)** — the List/Grid/Map views, adding objects, filling in details, and per-image curation
5. **[Your telescopes — the Devices page](devices.md)** — nicknames, planning limits, optics, what each telescope captured, and the Seestar's dark library
6. **[Processing prep & hardlinks](processing.md)** — the Siril sandbox, **Process in Siril** (one-click launch — and why to quit Siril between objects), the **AstroWizard** round-trip, **keeping working files under control** (how many past runs M110 keeps), and *what hardlinks mean for your files* (important)
7. **[Backing up your library](backup.md)** — local and cloud snapshots, retention, and how hardlinked backups behave
8. **[Session planning](planning.md)** — site profiles, the automatic target ranking, planning a night, and field guides
9. **[Publishing your collection](publishing.md)** — the static-site export and one-click GitHub Pages deploy
10. **[Using an AI assistant](assistant.md)** — connect your own assistant to your library, the skills and tools it gets, and why it can't change anything
11. **[On the roadmap](upcoming.md)** — features you'll see referenced in the UI that aren't finished yet

---

## Getting started

**Install.** Download the build for your platform (macOS · Linux · Windows) and run
it. The macOS build is **signed & notarized** and opens with no warning. The Windows
beta installer is **unsigned**, so SmartScreen will warn on first launch — click
**More info → Run anyway**. The Linux AppImage just needs to be made executable; pick `x86_64` for a
PC or `aarch64` for an Arm64 machine such as a Raspberry Pi 5. See
the download page for the per-platform details.

**First launch.** M110 asks where to keep your library — its **data folder**. The
default is `~/Documents/M110`. You can accept it or pick another location (for
example an external drive with room for years of subs). M110 creates the folder
structure and a starter catalog there; it never writes anywhere else.

**Your data is yours.** Everything M110 manages lives inside that one folder as plain
files (FITS, JP/PNG/TIFF, Markdown, TOML). There's no database to corrupt and no
lock-in — you can browse it in your file manager any time. Changing the data folder
later (**Settings › General**) takes effect on restart.

> 🔒 **M110 never touches your originals.** Ingest is always *preview-then-confirm*,
> and it **copies** from your telescope rather than moving — your capture files stay
> exactly where they are until you say otherwise.

---

## Getting around

M110 has a **sidebar** down the left side, grouped like a Mac source list:
**Overview**, then *Library* (**Deep Sky**, **Media**, **Journal**), *Workflow*
(**Import**, **Processing**) and *Observing* (**Planning**, **Devices**). ⌘1–⌘8 jump
to them in that order. M110 opens on **Overview** (a brand-new, empty library shows a
welcome card and an *Import images…* button there). Drag the sidebar's edge to resize
it, or hide it with **View › Hide Sidebar** (⌃⌘S) or the button at the top left.

The bar across the top names the place you're in, with a one-line summary
("65 objects · 34 deep · 316.8 h"). On the right it holds that place's controls:
the view switcher, the catalog picker and a **search** field (**⌘F**).

| Place | What it's for |
|---|---|
| **Overview** | A dashboard of collapsible sections: goal progress, priority targets, integration time & recent sessions, progress by category, and goal setup. |
| **Deep Sky** | Your collection — every object you've shot (and any you're tracking). This is the hub. |
| **Media** | Lunar, planetary, scenery and startrail photos and videos. |
| **Journal** | A reverse-chronological stream of object cards (hero + notes), a photo-blog of your imaging. |
| **Planning** | What to shoot next, and tonight's plan — site profiles, the automatic target ranking, the night scheduler, and saved field guides. See **[Session planning](planning.md)**. |
| **Import** | Bring in new captures from your telescope, a mounted card, or any folder. |
| **Processing** | The Siril processing-prep queue — what needs a first stack, what's out of date, and what has finished work ready to import. |
| **Devices** | Your telescopes — nicknames, planning limits, optics, what each one captured, and the Seestar's dark library. See **[the Devices page](devices.md)**. |

### Deep Sky

Deep Sky opens as a **thumbnail grid** (a wall of your objects). The view switcher in
the top bar shows them as a sortable **List**, the **Grid**, or a sky **Map**
(also **View › as List / as Grid / as Map**). Beside it are a catalog filter
(Messier, Caldwell, …) and a search field.

Click a row in the List (or **double-click** a tile in the Grid) to open an object's
**detail pane** — where most per-object work happens:
hero image, notes, the gallery (split into *Finished* and *Working files*), the
object's capture sessions, and its processing status. Set a hero, mark an image
finished/working, or import finished Siril work from here.

### Overview

Everything that isn't your object collection lives here as **collapsible sections**
(click a heading's triangle to open/close it; your choices are remembered):

- **Goals** — progress toward each catalog you're tracking.
- **Priority targets** — objects you've pinned (**Object › Pin as Priority**, or right-click in the
  Library). The **Planning** page adds the automatic ranking on top; pins always win.
- **Integration Time and Sessions** — hours per object, your last few sessions, and a
  **View all sessions…** button for the full log.
- **Progress by category** and **Goal checklists** — per-catalog membership with a green
  check for captured / deep-stacked.
- **Manage goals** — pick which catalogs you're working toward, or build a custom list.

### Menus, settings & updates

- **File** — **Import…** (⌘I), **Publish…**, **Back Up Now** / **Restore…** (to a local
  drive, the cloud, or both — see **[Backing up your library](backup.md)**), and
  **Settings…** (⌘, — on macOS it's in the M110 menu).
- **Edit** — **Undo / Redo** (Remove from Library and pin changes can be undone),
  Copy, Select All, and **Find** (⌘F).
- **View** — the places (⌘1–⌘8), **as List / Grid / Map**, Hide Sidebar, Hide
  Inspector (the detail pane), **Night Vision** (⇧⌘N), Enter Full Screen.
- **Object** — everything you can do to the selected object: Set Goal…, Pin as
  Priority, Deprioritize, Process in Siril, Send to AstroWizard…, Stack in
  StackingWizard…, Import Finished Work…, Export for Sharing… (⇧⌘E), Reveal Working
  Folder (⇧⌘R), Include in Publishing, Fill In Missing Metadata, Enrich Online, and
  Remove from Library (⌘⌫). Right-click menus are shortcuts to the same commands.
- **Library** — Refresh (⌘R), **Add Object…**, **Fill All Missing Metadata…** /
  **Enrich All Online…** (see **[the library page](library.md)**), Rebuild Working
  Folders, Clean Up Imported Sidecars….
- **Window** — Minimize (⌘M), Zoom, and the list of open windows (the image viewer
  is its own window).
- **Help** — **M110 Help** (opens this guide), **Report a Problem…** (a pre-filled
  bug report). **Check for Updates…** and **About M110** are in the M110 menu on macOS
  and in Help elsewhere.
- **Appearance / theme.** M110 follows your system light/dark appearance automatically;
  Settings › Appearance lets you force **Light** or **Dark** instead. The choice
  applies live and is remembered.
- **Night vision.** At the telescope, **View › Night Vision** (⇧⌘N) turns everything
  red on black, photos included (shown as dimmed red), so the screen doesn't spoil
  your dark adaptation. Toggle it off to return to the appearance you had.
- **Updates.** Once a day at most, M110 checks GitHub for a newer release and shows a
  quiet, dismissible banner if one is available (**Download · Skip this version · ✕**). No
  data is sent; turn the check off in Settings › General.
- **Settings** (⌘,) is one window with a pane for each area — **General, Processing,
  Tools, Backup, Assistant, Appearance** — and every change applies at once (there's
  no Save). Worth knowing: your **data folder**, the processing **workflows**
  to prepare (and your Siril path), the **finished-image hints** that decide what counts as
  a finished render vs. an intermediate, whether to import per-sub JPG previews, and the
  **AI assistant** connection (see **[Using an AI assistant](assistant.md)**).

**Slow operations** (refresh, ingest, backup) run in the background with a progress
dialog you can cancel — the window never freezes.

Next: **[Ingest & the library layout →](ingest.md)**
