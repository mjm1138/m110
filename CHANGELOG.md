# Changelog

All notable user-facing changes to M110 are recorded here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project aims to follow [Semantic Versioning](https://semver.org/) once it
reaches 1.0. Until then (pre-`0.1.0`), the detailed engineering history of how and
why each subsystem shipped lives in [`DONE.md`](DONE.md); this file summarizes the
changes a **user** would notice, per release.

## [Unreleased]

### Added
- **Linux on Arm64.** Releases now include an AppImage for Arm64 machines such as a
  Raspberry Pi 5, next to the Intel/AMD one: download the file ending in
  `aarch64.AppImage`. It needs Ubuntu 24.04, Raspberry Pi OS 13, Debian 13 or newer.

## [1.0.0-beta.3] - 2026-12-17

### Added
- **Merge or rename a capture target from the app.** A capture filed under the
  wrong name (the Cat's Eye saved as `C 6` beside your `NGC 6543`, or `M 31`
  next to `M31`) used to need moving folders by hand. Select the object and choose
  **Object › Merge or Rename Capture Target…** (also on the right-click menu). Type
  a new name to rename the folder, or pick another capture target to merge into;
  M110 suggests the object's main catalog name. You see every change before
  anything moves. Frames, stacks and finished work come along, a file that
  clashes with a different one of the same name is kept beside it, and the two
  journals are combined rather than one replacing the other (the destination's
  name and caption win, the other's hero pick and notes are added, and anything
  that disagreed is kept as a comment). Siril working folders, archived runs and
  hand-edited presets are kept. M110 refuses while a stack is running or Siril is
  working inside the folder, and before a merge it asks you to import any
  finished work still waiting in the old folder. Future imports under the old
  name go to the new one unless you untick that.
  ([#241](https://github.com/mjm1138/m110/issues/241))
- **Seestar S50 Pro support.** M110 now recognises the S50 Pro from its frames
  and names it "ZWO Seestar S50 Pro". Before this it was mistaken for a plain S50,
  so planning and integration goals used the S50's 250 mm optics instead of the
  Pro's 260 mm, and Siril prep set up the Naztronomy script for the wrong sensor.
  The S50 Pro is also in the Devices page's **Model** list, so you can pick it by
  hand. Siril prep needs version 2.0.7 or later of the Naztronomy script, the
  first to know the S50 Pro.
  ([#263](https://github.com/mjm1138/m110/issues/263))

### Changed
- **Importing finished work refreshes the Library faster.** After **Import
  Finished Work…**, M110 used to re-check your whole collection — every capture,
  every object's images — before the new image showed in the grid and the
  inspector. Now it updates only the object you imported into, which takes less than
  half the time on a large library. Every Sync is also a little quicker: M110 no
  longer re-reads the header of every stack it has already read.

### Security
- **The notes writer now checks where it writes.** Saving an object's notes
  (from the inspector, the assistant's accepted journal entry, or a capture-target
  merge) writes `Objects/<object>/journal.md`. The folder name came from the
  object's Library entry, and the writer itself didn't check it, so a name such as
  `..` would have put the file one level above `Objects/` (still inside your data
  folder), and on Windows a name containing `\` could have pointed it further
  away. Nothing in M110 could produce such a name: every caller only accepts an
  object already in your Library, and Library names come from folder names
  M110 has already cleaned. It would have taken someone editing your Library file
  by hand. We know of no case of it happening. The writer now refuses any name
  that isn't one ordinary folder directly inside `Objects/`, and writes nothing.
  Details in [`docs-archive/SECURITY_ASSESSMENT.md`](docs-archive/SECURITY_ASSESSMENT.md)
  F9. ([#244](https://github.com/mjm1138/m110/issues/244))

### Fixed
- **M110 could crash after a Sync while the Overview was loading pictures.** The
  Overview rebuilds its catalog board when a Sync finishes. If a cell's picture was
  still loading at that moment, it arrived for a board that no longer existed, and
  M110 showed the crash report ("Internal C++ object (CatalogBoard) already
  deleted"). A picture that arrives for a board, grid or table that has since been
  replaced is now ignored, on every page that loads thumbnails.
- **"In stack" no longer overcounts a blended image.** When you combine stacks
  with Siril's RGB composition (an Ha blend, say), Siril adds up the frame count
  and integration time of every layer, so the same frames get counted once per
  colour channel. Processing then showed more integration "in stack" than you
  ever captured (M81 M82: 64 hours from 30 hours of subs) and a meaningless
  rejection rate. M110 now works out the real figure from the stacks the blend
  was made from, when they are still in the target's folder or its Siril
  archives. When they aren't but the blend records its base stack, the figure is
  shown as a lower bound ("≥ 10:46"), with no rejection rate. Hover the cell to
  see which it is. Only when neither is possible does it fall back to your newest
  stack whose numbers add up.
- **Imported finished work never appeared in the Deep Sky grid.** After **Import
  Finished Work…** the inspector showed the new image, but the grid tile kept the
  old picture (or stayed empty, for an object's first finished image) — for good,
  however long you waited or wherever you clicked; only restarting M110 showed it.
  Two things caused it: a refresh after the import never rebuilt the grid, because
  the import doesn't change your capture totals; and a tile already showing a
  larger copy of the old picture refused the new one as "smaller" — which it
  always was once the inspector had narrowed the grid. The grid, the list and the
  Overview's catalog board now show the new picture as soon as the import's
  refresh finishes.
- **A failed stack's log was lost as soon as you tried again.** `m110-stack`
  (Siril or Stackhammer) writes its logs to the same file names on every run, so
  the retry overwrote the only record of why the previous attempt failed. Now a
  run that fails, is cancelled or is killed keeps a copy of its logs in a
  `failed-logs/` folder inside the Siril working folder, and says where. M110 keeps
  the five most recent failures per folder and removes older ones; a successful
  run's log stays where it always was. Kept logs are not included in backups.
  Attach them to a bug report when a stack fails.
  ([#243](https://github.com/mjm1138/m110/issues/243))
- **`m110-stack` under-reported plate-solve failures by night.** When some frames
  failed to plate-solve, the per-night breakdown counted only frames Siril said
  "did not solve" and missed the (usually more common) "no stars found" ones, so a
  run that lost 26 frames showed 11, and a bad night could go unflagged for
  `--exclude-night`. Every failed frame is now counted, and if Siril's log doesn't
  name some of them the report says how many it couldn't place on a night.
  ([#242](https://github.com/mjm1138/m110/issues/242))
- **Planning a Stackhammer stack crashed on a filter split into several job
  folders.** When M110 splits one filter's lights into job folders because they
  need different calibration (for example `IRCUT` and `IRCUT_20s`), both
  `m110-stack <job folder> --engine stackhammer` and the assistant's
  `plan_stackhammer` failed before showing anything. They now plan the folder and
  say which folders make up the split. Folders that aren't part of a split were
  never affected. ([#235](https://github.com/mjm1138/m110/issues/235))
- **Cloud backups failed straight away on some Windows PCs** with "OverflowError:
  Python int too large to convert to SQLite INTEGER". Windows gives each drive a
  random 64-bit serial number, and about half of them were too large for the
  record M110 keeps of files it has already hashed. Cloud backups now run on those
  drives, and if that record ever can't be used, the backup carries on by
  re-reading the files instead of stopping. Folder backups were not affected
  (#234).

## [1.0.0-beta.2] - 2026-12-04

### Security
- **Restoring from a tampered backup could write files outside the folder you
  chose.** A backup keeps a list of the files it holds, and Restore put each one
  back at the path the list gave, without checking that the path stayed inside the
  restore folder (or inside your library, when restoring into it). Someone able to
  change the files at your backup destination, such as a shared network folder or
  a cloud bucket whose keys other people hold, could have edited that list so that
  a restore created files elsewhere on your computer, anywhere your account can
  write. Replacing a file that already existed still needed your Yes at the
  overwrite prompt; creating a new one did not. It took write access to the
  destination *and* you restoring from that backup: a backup M110 wrote never
  contains such a path, backing up was not affected, and we know of no case of
  this being used. Restore now refuses any entry that is not a plain path inside
  the restore folder, restores the rest, and tells you how many it refused. The
  `restore.py` script inside a backup has the same check, but only in backups
  written from this version on: a copy already at your destination is replaced the
  next time you back up there. Details in
  [`docs-archive/SECURITY_ASSESSMENT.md`](docs-archive/SECURITY_ASSESSMENT.md) §2.5.
- **The assistant's stacking tools could be pointed at a folder outside your
  library.** `plan_stack` and `plan_stackhammer` took the capture folder's name
  from the assistant and used it as part of a path without checking it was one of
  your capture folders. A name written as a full path, or one using `..`, reached
  any folder on your computer that held a `lights` or `siril` subfolder. M110
  would then read the FITS headers there and send the summary to the assistant,
  and so to the AI model behind it: exposure lengths, capture dates, sensor
  temperatures, filter names and frame counts, and the folder's name. Not the
  images, and not any other kind of file. `plan_stackhammer` also ran Stackhammer's
  read-only measuring commands on that folder. Nothing was written or changed.
  This only applies if you have connected an assistant, and it would take the
  assistant being misled, for instance by text planted in a file it read, into
  asking for such a folder; we know of no case of it. Both tools, and the
  Stackhammer preset proposal, now accept only the name of a folder that exists
  under `Images/`. Details in
  [`docs-archive/SECURITY_ASSESSMENT.md`](docs-archive/SECURITY_ASSESSMENT.md) §2.4.
- **With "save plans straight to Plans/" on, the assistant's saves had no size
  or count limit, and M110 told you they couldn't happen.** Plans the assistant
  saves normally wait in a staging folder that is limited to 200 items, 2 MB each
  and 32 MB in all, so a misbehaving assistant can waste a little disk but not fill
  it. With the direct-save setting ticked (it is off by default), saves went into
  your `Plans/` folder with none of those limits, so an assistant stuck in a loop
  could have added plan files of any size until the disk was full. It could only
  ever add new files there: nothing could be changed, replaced or deleted, and
  with the setting off nothing was affected. The message shown when you connect an
  assistant, and the note in the staging folder, also said the staging folder was
  the only place the assistant could write, which was not true once you ticked the
  setting. Now a saved plan is limited to 2 MB either way, and direct saving stops
  adding to `Plans/` once the folder holds 2000 files or 512 MB; after that a plan
  waits for you in the review prompt as usual. That ceiling is set high on purpose,
  because your own plans count toward it: you should never meet it in normal use,
  and the most a looping assistant can now add is about half a gigabyte. Both
  messages now mention the setting. Details in
  [`docs-archive/SECURITY_ASSESSMENT.md`](docs-archive/SECURITY_ASSESSMENT.md) §2.4.
- **Publishing could delete or upload files that weren't part of your site.**
  Publishing assumed the site folder you picked held nothing but M110's own
  output. If you chose a folder that already had other files in it, such as
  Documents or an existing website folder, two things could happen. Re-publishing
  deleted files of yours inside its `img` and `objects` subfolders, permanently,
  not to the Trash. And with **Deploy to GitHub Pages** on, *every* file in the
  folder was pushed to your GitHub repository, which is public unless you made it
  private. Nothing outside the chosen folder was affected, and the default
  folder (`~/Documents/M110 Site`) was safe unless you added files to it. M110 now
  keeps a list of the files it wrote, and only ever removes or uploads those. It
  also refuses to publish into a folder that already has files it didn't create.
  A folder you've published to before keeps working. Details in
  [`docs-archive/SECURITY_ASSESSMENT.md`](docs-archive/SECURITY_ASSESSMENT.md) §2.1.

### Changed
- **The assistant now tells you where its suggestions go.** It used to say a
  proposed journal entry had to be pasted into Object Notes by hand, and that a
  night plan could only be saved from the Planning page. In fact both wait for you
  in M110's review prompt (or the assistant can save the plan for you). The
  assistant's instructions and the [assistant guide](docs/assistant.md) now say so.
- **[SECURITY.md](SECURITY.md) now mentions the cloud backup key.** It said M110
  stores no credentials. If you set up an S3 backup, M110 keeps that destination's
  secret key in your system keychain (never in settings), and the page now says so.

### Fixed
- **StackingWizard's field maps no longer show up as finished images.**
  StackingWizard 1.1 saves a field map (`…_field_map.jpg`) beside every mosaic it
  stacks, and can also save a frames-deep map (`…_depth.png`). If you stacked in
  your object's `astrowizard/` folder, **Import finished work** offered both as
  finished images, ticked, and could pick one as the object's hero. They are now
  treated as part of the stack: never offered, and left beside it when M110 tidies
  the folder after an import.
- **Sync is fast again.** On a large library, every Sync had slowed back down to
  well over 10 seconds, and the window froze for a few seconds as it finished. The
  biggest costs were re-reading every N.I.N.A. frame on every Sync, re-reading a
  large calibration library on every launch, and checking that library once per
  object. On a test library the size of a real one (75 objects, about 60,000
  frames, 1,500 calibration frames), a Sync with nothing new now takes about 2
  seconds instead of 7 to 16, the first one after launch about 2.5 instead of 8,
  and the pause at the end, while the window catches up, is about a tenth of a
  second instead of about 3. Only the page you are looking at is redrawn when a Sync
  finishes; the others are redrawn when you open them. The first Sync after you
  update is still slow, once, while M110 records what it now remembers.
  ([report](docs-archive/sync-perf-2026-12/REPORT.md))
- **The object pane shows the whole picture.** The large image at the top of an
  object's pane was cropped to fill the width, so a tall (portrait) image lost much
  of its top and bottom. It now shows the entire image, scaled to fit: a wide image
  spans the pane, and a tall one is centred with a dark band either side. Thumbnails
  in the Deep Sky grid still fill their tiles as before.
- **A backup history could lose files when one backup's index couldn't be read.**
  With the pooled (deduplicated) backup format, the weekly cleanup of unused data
  decides what to keep by reading every backup's index. If one index couldn't be
  read at that moment (a network share dropping out, a failed cloud download, a
  damaged file), that backup was treated as holding nothing, and files only it
  contained — often frames you had since deleted from the library — were removed
  from the destination. The backup still appeared in the restore list, but
  restored with gaps. The cleanup now does nothing unless it can read every
  backup's index, and tries again next time.
- **Saving an integration goal could wipe all your other goals.** A goal reason
  containing a line break (most likely from an assistant suggestion) was saved in a
  form M110 then couldn't read back, so every goal reverted to its default, and the
  next goal you set replaced the file with just that one. Reasons with line breaks
  and other special characters now save and read back correctly, and if the goals
  file ever can't be read, M110 tells you and leaves it alone instead of
  overwriting it. The same special-character fix applies to the Library, goal
  lists, pins, telescope names and site profiles.
- **Stacking a plain folder of frames could delete a neighbouring `process`
  folder.** When `m110-stack` (or the assistant) stacks a folder of frames that
  isn't part of an M110 library, Siril works in that folder's parent. If the
  parent already had a folder named `process` with your own files in it, it was
  deleted along with Siril's scratch files after a successful stack. M110 now
  leaves a `process` folder it didn't create in place and says so.
- **Settings no longer freezes M110 when a backup drive stops responding.** If
  the backup destination was on a network share that had gone unresponsive,
  retyping the destination, switching to another Settings pane, or closing or
  minimising the Settings window made the whole app hang until the share came
  back, which might be never. M110 now stops waiting for that check straight away.
- **Your settings could all reset at once.** M110 saves preferences (your library
  folder, backup destinations, app paths) to one settings file, sometimes from two
  places at the same moment — a backup finishing while you resized a panel, say. If
  one save caught the file half-written, or the file had a typo from hand-editing,
  M110 read it as empty and the next save kept only the one setting being changed,
  so the app could open a fresh, empty library folder on the next launch. Settings
  are now saved one at a time and swapped in whole, and if the file can't be read
  M110 tells you and leaves it alone instead of overwriting it. The warning has a
  **Reveal in Finder** button (the file is in a hidden folder) and explains that
  deleting the file, rather than fixing it, resets every preference, including
  which library folder M110 opens.
- **A damaged goals, pins or telescope file could be replaced with a nearly empty
  one.** If one of these files couldn't be read (a typo from hand-editing, say),
  M110 treated it as empty, and the next change you made — pinning an object,
  editing a goal list, naming a telescope, saving a site profile — rewrote it with
  only that change, losing everything else in it. M110 now tells you which file
  can't be read and leaves it alone until it's fixed. These files are also now
  saved whole, so a crash mid-save can't leave half a file behind.
- **Assistant suggestions are checked before they're applied.** A suggested pin or
  journal note naming an object that isn't in your library is now refused, both
  when the assistant proposes it and again when you accept it, instead of being
  written as is.
- **A typo in your library file no longer stops M110 from opening, or files
  things in the wrong place.** If `library.toml` couldn't be read (a hand-edit
  like `True` instead of `true`), M110 could fail to open, show some pages
  empty without saying why, file newly imported frames under the wrong object,
  or put journal notes in the wrong folder. Now every page opens (showing an
  empty library), Sync reports which line of which file to fix, and anything that
  would import, save notes or change the library waits until the file is fixed.
  Pins and library removals that can't be saved say so, and aren't added to
  Edit › Undo.
- **A cloud restore could report success when nothing was restored.** If your
  cloud credentials had expired or been revoked, or the provider refused or
  throttled requests, restoring from a deduplicated backup finished with "Restored
  0 file(s), skipped N existing", as if the files were already in place. Verifying
  a backup during a network drop could likewise say files or the whole backup were
  missing when they were only unreachable. Restore and Verify now stop with the
  real error, and a restore tells you separately about any files the backup
  doesn't contain.

## [1.0.0-beta.1] - 2026-11-23

### Changed
- **Planning puts tonight's plan first.** *Plan a night* now sits right under
  Location and opens by default, followed by your saved field guides; the ranked
  priority targets are further down.
- **Planning always shows the telescope.** The Telescope next to Location used to
  appear only when you had more than one; now it always says which telescope the
  plan and the ranking are for (its name, a picker when there's a choice, or
  "None yet — planning for a Seestar S50" before your first capture). The ranking
  judges each target by that telescope's integration goals.
- **Plans show Start, Duration and End.** The night plan, saved field guides and
  the list of saved guides now show each slot's start, its length ("1h 30m") and
  its end time, the way most sequencers list a night. The saved-guides list shows
  when each night's schedule starts and ends; guides saved earlier show their span
  too. A plan with no sequenced schedule now shows each target's start, how long
  it stays up, and when it leaves, instead of a time range under "Duration".
- **The object's name and close button stay at the top of the details pane.** The
  name, common name and facts line now sit above the hero image, with **✕** at the
  pane's top right, and they stay put while you scroll through the details, notes
  and gallery. Before, the ✕ sat under the image beside the name and scrolled away
  with everything else.
- **Deep Sky's grid holds still when you click.** A click on a tile now only
  selects it; **double-click** it (or press Return or Space) to open its details
  beside the grid. Opening the details narrows the grid, so before, a double-click's
  second click could land on a different object that had moved under the pointer.
  Once the details are open, a single click on another tile switches to it, and
  nothing moves. ✕ closes the details and keeps the tile selected, so the Object
  menu still acts on it. The List and Map views work as before. The grid
  scrolls to keep the object you opened in view while it reflows beside the details
  (and when you resize the window), the same as opening an object from Processing.
- **Tables line up.** Every number column now has its heading right-aligned over
  its figures, and numbers use tabular figures throughout: on the Overview,
  Planning, Processing, Devices, Sessions, the object pane and Import. A sorted
  column's arrow no longer sits on top of its heading. Where a table's columns
  don't fill its width, the heading bar and each row's stripe and selection
  still run all the way across, like other Mac tables.
- **Names are never cut short in tables.** Processing showed "NG…" for NGC
  objects; target and object names now always show in full, and rows with and
  without a thumbnail line up. The Devices list no longer scrolls sideways (a
  device's model is in its tooltip), and Deep Sky's List view fits the window,
  with long common names shortened instead of designations.
- **Planning: "#" is now "Rank".** With *Visible tonight* on, targets that aren't up
  are hidden, so the ranks skip numbers; the column's tooltip says so.
- **The window buttons sit level with the title bar on macOS.** The close,
  minimise and zoom buttons are centred on the header bar instead of near the top
  edge.
- **Picture-first grid tiles.** Deep Sky and Media tiles are now the image itself,
  with the name over a soft shadow at the bottom and the status as a small coloured
  dot and label ("Deep", "62%", "Initial"). The integration time and session count
  moved to the tile's tooltip. Names that are too long lose the status label
  before they get cut short. Media filenames are shortened in the middle, so the
  extension stays visible.
- **The grid fills the width.** Rows of tiles now stretch to the full width of the
  window, with no ragged gap on the right. The Tile size slider sets roughly how
  big the tiles are, and they adjust as you resize the window or open the detail
  pane. Thumbnails are sharper on Retina screens.
- **A redesigned object pane.** The picture now runs the full width of the pane at
  the top, followed by the name, an **Integration** card (total time, a bar
  towards your goal and the goal itself), a **Details** list (sessions, frames,
  filters, last capture, telescope, then the catalogue facts), the
  **Processing** buttons with *Process in Siril* highlighted, and your notes. The
  notes no longer repeat the object's name as a big heading (the file keeps it,
  and Edit shows it), and they take only as much room as they need. The close
  button is now an ✕ icon.
- **The Journal feed doesn't repeat each object's name** as a heading inside its
  notes.
- **The Overview opens on your catalog board.** Every object in a goal (all 110
  Messier objects, say) is a tile in catalogue order: captured ones show their
  picture, and a coloured line along the bottom fills toward the object's
  integration goal (Initial, in progress, Deep). Objects you haven't captured yet
  are empty slots. Hover for the name and status, and click a captured one to open
  it. If more than one goal is active, a menu beside the count picks which goal
  the board shows, and the Overview remembers your choice. A new, empty store
  shows the board too.
- **Deep Sky's hover text names the object.** Hovering an object in the List,
  Grid or Map view now shows the same thing in all three: its designation, its
  common name ("M42", "Orion Nebula") and where its capture stands ("Initial ·
  0:04 · 1 session", or *Not captured yet*). In the List the whole row hovers
  alike; the Status cell also explains the status and lists your goal per
  telescope, as before. The map keeps the picture above the text.
- **Goals show as progress bars.** Each active goal is one row: a bar (deep, then
  captured) and its count, instead of a table of numbers. In *Integration Time and
  Sessions*, each object's status has a small bar toward its goal.
- **Night vision.** **View › Night Vision** (⇧⌘N), or Settings › Appearance, turns
  M110 red on black for use at the telescope. Your photos, thumbnails and the sky
  map's stars are shown in dimmed red too, so nothing on screen spoils your dark
  adaptation. Menus and scroll bars switch to dark (macOS can't tint them red).
  Turning it off goes back to the appearance you had before.
- **Small fixes across the themes.** Checkbox ticks are now dark on gold in dark
  mode, so they're easier to see. The assistant and update banners, and the search
  field's magnifier, now follow a change of light/dark appearance straight away.
  Planning's *Of goal* column is now **Progress**, and Devices says "Planning uses
  this telescope."
- **Settings is one window with a pane for each area.** **Settings…** (⌘,) now
  opens a window with **General · Processing · Tools · Backup · Assistant ·
  Appearance** across the top, instead of one long scrolling sheet. Every change
  applies the moment you make it — there's no Save or Close button; close the
  window with ⌘W. The descriptions are now one line each, with shorter help text
  underneath. Changing the data folder is saved at once, with a note that it takes
  effect after you restart.
- **Backup lives in Settings, and File › Back Up Now runs it.** The Back Up window
  is now the **Backup** pane in Settings, with a **Local drive | Cloud** switch. It
  keeps each setting as you change it, so there's no Save button any more. **File ›
  Back Up Now** backs up to every destination you've set up, one after the other,
  in the background, and the status bar says how it went. With nothing set up yet,
  it opens the Backup pane instead.
- **Import keeps its Source row, and says what to do next.** The Source menu and
  **Browse…** stay at the top of the Import page as before. Until you pick a
  source, the space where the table goes offers the next step: **Import from
  Seestar — <name>** when a Seestar is connected, otherwise **Choose Folder…**,
  plus your recent folders one click away. A folder with nothing to import stays
  chosen and says **No frames found in <folder>**, with Rescan ready, instead of
  going back to the start. A long folder path no longer widens the window, and the
  holding area shrinks to one line ("Nothing held.") while it's empty.

### Fixed
- **Old Overview tables no longer show through a dialog.** When a sync finished
  just as a dialog opened (such as the one-time backup suggestion), the Overview
  could show its previous tables over the new ones until the dialog closed.
- **A sync that finished while you were editing notes is no longer lost.** The
  pages now update once you save or cancel the edit, instead of waiting for the
  next sync.
- **Restoring from an older backup puts files where this version looks for them.**
  When you restored just some files into your Library from a backup made by an
  earlier version of M110, they could come back in the old layout. A telescope's
  stack, for example, went back into a `seestar-stacks` folder that nothing reads
  any more, so it seemed to be missing. Restored files are now moved into the
  current layout. A backup made by a *newer* version of M110 can't be restored into
  your Library (update M110 first), but you can still extract its files to a folder.

### Security
- **The sky map's chart library is pinned to a reviewed version.** M110's builds
  installed [uranometria](https://github.com/devonjones/uranometria) from whatever
  its main branch held on the day of the build. That library isn't on PyPI, so the
  usual dependency checks (Dependabot, `pip-audit`) can't see it. An unreviewed
  upstream change, accidental or malicious, would have gone straight into the Linux
  and Windows downloads. Builds now install one fixed commit, and moving to a new
  one is a reviewed change. We know of no problem with the library itself; this was
  finding F8 (Medium once it reached packaged builds) in
  [`docs-archive/SECURITY_ASSESSMENT.md`](docs-archive/SECURITY_ASSESSMENT.md).

### Added
- **Objects pick up new darks and flats by themselves.** When you import
  calibration frames, or a new version of M110 changes how frames are matched,
  every object's Siril working folder is now checked again in the background. Its
  darks, flats and biases are swapped for the better match, and the status bar
  says which objects changed. Nothing runs while a stack is going or while
  finished output waits to be imported. A hand-edited Naztronomy preset keeps your
  edits; only its darks/flats/biases switches follow what is linked. To check one
  object yourself, right-click it on the Processing page and choose **Re-match
  Calibration…**, which shows what would change before it changes anything.
- **Re-match Calibration from the Library.** Right-click any object in Deep Sky
  (or use **Object › Re-match Calibration**) to check its darks, flats and biases
  against your calibration library, not just objects on the Processing page. As
  before, it shows what would change and changes nothing until you confirm.
- **Stackhammer, a second stacking engine.** If you have
  [Stackhammer](https://github.com/mjm1138/stackhammer) (a faster stacker for
  Siril on Macs with Apple silicon, with local normalization for nights that
  differ), `m110-stack "M101" --engine stackhammer` proposes a stack with it and
  `--run` makes one: Siril calibrates and plate-solves, Stackhammer stacks. Set
  its options by its own names with `--set weight=noise`. M110 finds Stackhammer
  from Preferences → Processing tools, or from the Stackhammer script installed
  in Siril.
- **The assistant knows Stackhammer.** A new *Stack with Stackhammer* skill and
  a `plan_stackhammer` tool report every Stackhammer setting with its reason and
  the calibration it matched for your subs, and try alternatives. The assistant
  can propose a **Stackhammer preset** for a target; once you accept it in M110,
  the Stackhammer window in Siril opens on those settings and `m110-stack` uses
  them. As before, the assistant cannot start a stack.
- **N.I.N.A. and PINS imports.** Frames captured with N.I.N.A. (or PINS, its
  Raspberry Pi edition) now import cleanly, whatever file pattern you set in N.I.N.A.:
  M110 routes them by their FITS headers, not by folder names. The Import page
  labels them **N.I.N.A.**
  - **Mosaic panels stay together.** N.I.N.A.'s framing assistant names panels
    "M 45 Panel 1", "M 45 Panel 2" and so on, in any of its languages. They now
    import as one **M45_mosaic** dataset instead of one new object per panel.
  - **Darks go to your telescope's dark library.** A dark, flat or bias with no
    target goes to **Calibration/&lt;telescope&gt;/**. It no longer creates an
    object named "DARK".
  - **One Seestar, not two.** A Seestar driven by N.I.N.A. over Alpaca reports
    itself as "S50 Prime". M110 now reads the unit's serial from the camera name,
    so these frames join the same telescope on the Devices page as the subs from
    the Seestar app.
- **Calibration follows how a frame was captured.** The Seestar app subtracts a dark
  on the telescope before saving each sub. The same telescope driven by N.I.N.A.
  does not, so those frames are now calibrated with darks.
- **One object can mix Seestar-app and N.I.N.A. captures.** When the frames you stack
  need different calibration, **m110-stack** calibrates each set with its own match
  and then stacks them together. That covers app subs (no dark) beside N.I.N.A. subs
  (dark), and also two exposures, which used to stack with no calibration at all.
  N.I.N.A.'s name for the Seestar's UV/IR-cut filter ("IR") now reads as the app's
  "IRCUT", so both kinds of capture are treated as one filter.
- **…in the Siril GUI too.** Siril prep now gives each kind its own job folder: for
  example `siril/IRCUT/` holds the app subs and gets no darks, and
  `siril/IRCUT_30s/` holds the N.I.N.A. subs with their darks. The Naztronomy script
  then calibrates each correctly; stack each folder and combine the stacks in Siril.
  Point **m110-stack** at either folder and it stacks both in one pass.
  Prep also writes `siril/.m110_calibration.json`, which names the master dark (or
  raw dark set) chosen for each job folder's lights and why, so other tools such as
  Stackhammer can use the same calibration.
- **A Seestar sub that doesn't say how it was captured isn't guessed at.** The
  Seestar app marks its subs (`CREATOR`, `BIAS`), and N.I.N.A. marks its own
  (`SWCREATE`). A sub with none of these is not calibrated, and M110 says why, rather
  than assume either way.
- **Raw darks become a master automatically.** Calibration frames shot one at a
  time (as N.I.N.A. takes them) are grouped by exposure, gain, night and
  temperature. Siril prep links the matching set, and **m110-stack** builds the
  master dark, flat or bias itself before calibrating. On the Devices page each set
  is one row ("20 raw frames · 2026-11-06 · 5.7 °C").
- **Retarget an off-catalog target from the Import preview.** A target named for a
  field, such as "NGC 2024 IC 434", gets a dropdown that offers the catalog objects
  in its name, plus the nearest one to where the telescope pointed.

### Changed
- **A new look, first part of the 1.0 redesign.** M110 now looks like a Mac photo
  app with an astronomer's-notebook feel, not a developer tool:
  - **Warm colors.** Dark mode is warm graphite with clearer steps between panels and
    far fewer boxes drawn around things. Light mode is warm paper. Photos sit on a
    dark well in dark mode and on a medium gray in light mode, never on white. The
    accent is brass, and text on it is easy to read. Selected rows no longer
    fail contrast checks.
  - **Status names are the same everywhere: Deep · 62% · Initial**, in sage, slate
    and terracotta. "In progress" no longer looks like a selection. Hover a status
    to see what "Deep" means.
  - **Type and icons.** Object names, page titles and notes use the Newsreader
    serif ("M81 *Bode's Galaxy*"). Section labels are small capitals, and number
    columns line up. Icons are drawn from one set (Lucide), in the sidebar, the
    toolbar and the image viewer, where they replace "⤓ Export…", "ⓘ Info" and
    "‹ Prev".
- **A grouped sidebar, and Overview opens first.** The sidebar is grouped: Overview ·
  *Library:* Deep Sky, Media, Journal · *Workflow:* Import, Processing ·
  *Observing:* Planning, Devices. Each place has an icon and a live count. Media
  and the Journal (the old Feed view) are now places of their own instead of tabs
  inside the Library. You can widen, narrow or hide the sidebar (View › Hide
  Sidebar, ⌃⌘S). M110 now opens on Overview.
- **A toolbar instead of stacked controls.** The top of the window names the place
  you're in ("Deep Sky · 65 objects · 34 deep · 316.8 h") and holds that place's
  view switcher, catalog picker and search field. On a Mac the sidebar now runs
  the full height of the window, under the window buttons. Drag the top bar to
  move the window; double-click it to zoom.
- **Mac-style menus.** The menu bar is now File · Edit · View · Object · Library ·
  Window · Help:
  - **Edit** has **Undo / Redo**. You can undo Remove from Library and pin or
    deprioritize changes, so Remove from Library no longer asks "are you sure?".
    Edit also has Copy, Select All and **Find (⌘F)**, which jumps to the search field.
  - **Object** has every action for the selected object: Set Goal…, Pin as
    Priority, Process in Siril, Send to AstroWizard…, Export for Sharing… (⇧⌘E),
    Reveal Working Folder (⇧⌘R), Remove from Library (⌘⌫) and more. Before,
    most of these were only in right-click menus or detail-pane buttons.
  - **View** switches views (as List / Grid / Map) and can hide the sidebar or
    the inspector. **Window** has Minimize (⌘M), Zoom and a list of open windows.
  - **Back Up… and Restore…** moved to File. The Tools menu is gone: *Prepare
    working folders* is now **Library › Rebuild Working Folders**, and *Clean up
    imported sidecars* is in the Library menu too. **Settings…** (⌘,) and **Check
    for Updates…** are in the M110 menu on a Mac.
- **Compact tables.** Rows are shorter and have no cell grid, so you see more of
  each table at once. The duplicate title at the top of each page is gone; the
  toolbar names the page.
- **A quieter status bar.** It only shows sync, backup and import progress. The data
  folder path no longer sits there all the time; you can find it in About and in
  Settings.
- **`seestar-stacks` is now `device-stacks`.** Each target's folder of on-telescope
  stacks (`Images/<target>/seestar-stacks/`) holds Dwarf 3 and Draco stacks too, so
  it now has a name that fits every telescope. M110 renames it for you the first
  time this version opens your library — nothing to do, and nothing is lost: if
  both folders somehow exist, their contents are merged, a file whose name is taken
  is kept alongside as `<name>-2`, and an exact duplicate is left where it was. In
  the gallery these images are now labelled **Device stack**, and the import
  preview calls them **device stack**. If you point another program (or an older
  M110) at that folder, update it to the new name.
- **Process in Siril shows its folders where you click.** When an object's working
  folder is split (by filter, like LP and IRCUT, or by calibration), right-clicking
  it now shows a **Process in Siril ▸** submenu listing each folder, and the detail
  page's **Process in Siril** button drops down the same list. Before, a second menu
  popped up only after the first one closed, and it was easy to miss.

### Fixed
- **A flat or dark on a different colour grid is no longer used.** The Seestar
  app saves its subs with a different colour layout (GRBG) from the one N.I.N.A.
  writes (RGGB). A N.I.N.A. flat applied to app subs would correct each pixel with
  its neighbour's value, adding colour errors. M110 now only matches calibration
  frames whose colour layout is the same as the lights', and the job's notes say
  when that left it without one. A flat taken more than 30 days from the lights is
  still used, with a note to check for dust rings.
- **Re-preparing an object no longer leaves the old dark beside the new one.**
  When new lights arrived and the best dark had changed, the old dark stayed in
  the working folder next to the new one, and both were used. Old links are now
  removed. So is a working folder's `lights/` left over from before it was split
  by filter, so Siril is never opened on a stale, partial set of subs.
- **A dark much warmer than your lights is no longer used.** M110 matched a dark
  by nearest temperature, however far off. Measured on real Seestar S50 frames, a
  dark more than about 8 °C warmer than the lights removes hot pixels so hard that
  they come out as dark holes, which is worse than no dark at all. M110 now skips
  any dark more than 7 °C warmer, takes a cooler one if there is one (cooler darks
  still help), and otherwise links no dark and says why in the job's notes.
- **Progress windows have room around Cancel.** On a Mac, the progress bar in
  the Import, backup, restore, publish and export progress windows touched the
  Cancel button. There is now a gap between them.
- **"Remember alias?" remembers the target name.** After you retarget a row, the
  alias now keys on the name in the frames' headers. It used to key on the folder,
  and with N.I.N.A.'s stock layout every target shares one `LIGHT` folder.
- **m110-stack calibration works in Siril 1.4.5.** Every calibrated stack failed at
  `calibrate` ("… not found"). Siril read the quotes around the master's path as
  part of the file name. Each option is now quoted the way Siril expects, spaces in
  paths included.
- **Session dates for headers with local time.** A session from N.I.N.A. is dated by
  the site's local date (`DATE-LOC`), the same way as Seestar sessions. An evening
  in the Americas is no longer dated as the next day.
- **Combined targets with NGC/IC names count for both objects.** A target such as
  "NGC 2024 IC 434" now counts toward NGC 2024 and IC 434, the way "M81 M82" already
  did.

## [0.3.0-beta.10] - 2026-11-03

### Added
- **A third capture status: how far along you are.** Objects now read **Initial**
  (yellow) when you've barely started, **"62% of goal"** (blue) once you're a
  quarter of the way, and **Deep Stack** (green) when you reach the goal — in the
  Library, the object pane, the sky map (with a new legend entry) and on your
  published site.
- **Goals are per telescope.** Each telescope model now has its own integration
  goal for an object: a Dwarf 3 or an S30 is no longer measured against the S50's
  numbers. Defaults come from the object type, scaled by the telescope's f-ratio
  (a faster scope needs less time). Two units of the same model count together.
  Hover the status in the Library to see each telescope's progress.
- **Priority targets are ranked for the telescope you're planning with.** An object
  you've finished on one scope still counts as new work on another, unless it's in
  a goal that any telescope can satisfy (more below). Switching telescope in
  Planning re-ranks at once, and the ranking shows each target's **Of goal**
  progress; hover it to see which telescope that's for.
- **A goal can belong to one telescope.** A goal such as Messier can count captures
  from **any telescope** (the default, as before) or from **one telescope model**
  only, so "Messier again, on the new scope" isn't marked done by the old one.
  Goal counts, the Overview checklists and the sky map follow the goal's telescope.
- **The assistant can suggest an integration goal.** `propose_integration_goal`
  proposes how many minutes an object needs on a telescope (say, after measuring
  the noise in the faint outer disk), with the before/after progress and ranking.
  You accept it from the assistant banner, as with its other suggestions.
- **Set an object's integration goal yourself.** The object's detail pane has an
  **Integration goals** section: one row per telescope with its progress and a
  **Set goal…** button (minutes, plus an optional reason kept with the number; for
  a goal you've set, the same dialog has **Use default**). Statuses and the Planning
  ranking follow at once.
- **Choose which telescope a goal counts.** Under Overview → Manage goals, each
  active goal has a telescope choice (Any telescope, or one), and **Track for
  another telescope…** copies a goal for one telescope — e.g. *Messier · Draco*
  alongside your everyday Messier.
- **Optics on the Devices page.** Each telescope shows its aperture, focal length,
  f-ratio and pixel size, and how that scales its goals. For a telescope M110 doesn't
  recognise you can enter them, which gives its goals a proper default.

### Changed
- **Status is judged per telescope, not on all your time added together.** Minutes
  from two different telescopes don't stack into one picture, so an object no longer
  turns Deep Stack from their sum; it shows its best telescope's progress. If you
  shoot with more than one telescope, or with anything other than an S50, some
  objects will change status after this update.
- The sky map legend says **Initial** where it said **Captured**, matching the
  status pill.
- **`priorities.toml` is retired.** M110 stopped reading it long ago (the ranking is
  automatic), yet every library still got one, so editing it silently did nothing.
  New libraries no longer get it, and an existing one gains a comment at the top
  saying it isn't read — your text is kept. Library format version 5.
- The assistant's `get_object` and `get_image` report the goal for the telescope
  you're planning with, and every telescope's progress on the object.
- **The StackingWizard guide is up to date again.** It said mono and filter sets
  weren't supported and sent you to Siril for those targets; StackingWizard has
  handled them since the end of August — a night of Ha/OIII/SII or LRGB stacks per
  filter, and the set goes on to AstroWizard's *Combine Mono Channels*. The guide
  also now says a night can leave **several** stacks in the folder rather than one
  (one per filter, plus mosaic and combined-night forms — M110 already recognised
  all of them), and warns that a stack made with StackingWizard's Drizzle option
  won't plate-solve, because drizzling drops the header cards that tie the picture
  to the sky.

### Fixed
- **Enrich online works when Simbad's main server is down.** It now uses Simbad's
  Harvard mirror when the Strasbourg server doesn't answer (it was unreachable for
  days in early November), and it gives up in seconds rather than over a minute. If
  neither answers, the message says so plainly instead of listing possible causes.
- **Enrich online fills in objects that have no V magnitude.** M 1, NGC 6992, IC 434
  and others came back as "not found", so their type and size were never filled in.
- **Quitting no longer stalls for several seconds.** Clicking back into M110 starts a
  sync of your library, so quitting right afterwards waited for the whole sync to
  finish (up to 18 seconds on a large library). Quit now stops the sync where it is,
  and nothing is left half-written. The next launch syncs as usual.
- **The assistant's stacking command now runs as pasted.** It gave a bare
  `m110-stack`, which isn't on your PATH, so the terminal answered *command not
  found*. It now gives the full path of the `m110-stack` that comes with the M110
  app you have open, and says which install that is. If several copies of M110 are
  installed, it picks the one you're running.
- **Planning's priority targets show proper names for objects you haven't shot
  yet.** A goal member not yet in your Library showed an internal id such as
  `ngc-7009` or `m92`. It now shows its catalog designations, e.g. **C55 (NGC 7009,
  Ben 126)**, the same label the Overview checklists use.
- **An object no longer loses its cover image to one damaged file.** If the image
  M110 would normally pick (say, a truncated or half-copied PNG) can't be opened,
  it now uses the next best one, such as the JPG or the FITS stack beside it,
  instead of showing no image at all.
- **Choosing a telescope on the Devices page now reaches Planning.** "Use for planning",
  a new nickname, retiring a telescope or saving its limits changed the setting, but
  Planning's Telescope picker kept showing the old one until the next sync, even
  though the ranking and night plan already used the new telescope.
- **The object pane no longer scrolls sideways when it shows integration goals.** At the
  default window size a goal row was wider than the pane, so the pane scrolled
  horizontally and the goal buttons were cut off. The goal dialog is also wider, so its
  title isn't truncated.
- **`m110-stack --feather 0` now turns feathering off.** It was ignored, so a mosaic
  still stacked with its default 30 px feathering. The same was true when the assistant
  proposed `feather: 0`, although its command said `--feather 0`. Turning feathering off
  on a mosaic now also warns that it can leave visible tile edges.
- **`m110-stack --drizzle 0` now turns drizzle off,** the same as `--no-drizzle`. It
  used to turn drizzle on at scale 0, which also skipped debayering. A negative
  `--drizzle` or `--feather` is now refused with a message.
- **The assistant's object list shows how many sessions each object has.** `list_objects`
  reported 0 sessions for every object, even ones you've shot on many nights; asking
  about a single object (`get_object`) already gave the right number.

## [0.3.0-beta.9] - 2026-10-22

### Added
- **Your Seestar's dark library comes in with your captures.** Recent Seestar
  firmware keeps its master darks in a `darklibrary` folder next to `MyWorks`.
  Importing from the Seestar — its entry on the Import page, or browsing to its
  `MyWorks` folder — now offers them as a **master darks** row and copies them into
  `Calibration/<your telescope>/darks/` (named after your unit, e.g.
  `S50_15e7e390`); reconnecting copies only new ones.
  M110 never applies them: the Seestar already subtracts a dark from every sub
  before saving it, and doing it again would subtract twice. If you put darks on a
  Seestar object yourself, Siril prep and `m110-stack` now warn about that.
- **See which dark each capture got, and how far off it was.** The Sessions tables
  have a new **Dark** column: the dark the Seestar most likely used for that capture
  and how far the sensor's temperature drifted from it ("24.9 °C · Δ10.5 ⚠"). Over
  3 °C, hot pixels in the drifted subs come out over- or under-subtracted;
  `m110-stack` warns about those frames and `--max-dark-gap 3` (also available to
  the assistant) leaves them out. The Seestar doesn't record which dark it used, so
  M110 works it out from when each dark was made and the sensor temperature, and
  says whether a link is confirmed or inferred.
- **A Devices page.** Every telescope you've imported from now has its own place
  on the left-hand rail (the last entry, Ctrl+6): what it captured (total time,
  nights, and how long it spent on each object), its dark library (with previews),
  every capture with the dark it used, and its sensor health over time. Give a
  scope a nickname, tell M110 its model when it can't tell from the files, or mark
  one retired to tidy it out of the list. A dark is named the same way everywhere
  ("Oct 15 21:52 · 13.9 °C"), and selecting a capture highlights the dark(s) it
  used — or a dark, the captures it served. Right-click a dark or a capture to
  reveal the file in Finder.
- **Planning plans for your telescope.** Night plans used the Seestar S50's limits
  whatever you own. Planning now plans for the telescope you pick — a **Telescope**
  choice next to Location appears once M110 knows more than one, and the Devices page
  has **Use for planning** — with that model's limits (a Dwarf's softer 80° ceiling,
  for example). Adjust a telescope's start ceiling, exposure or gain on its Devices
  page; field guides now say which telescope a plan is for.
- **Sessions show which telescope shot them.** The session tables have a
  **Device** column, and two scopes shooting the same object on the same night are
  now two sessions rather than one merged row.
- **A calibration library per telescope.** Your library now has a top-level
  `Calibration/<telescope>/` folder (`darks/`, `flats/`, `biases/`) for master
  calibration frames that belong to a telescope rather than to one object. The
  folder is named after the telescope's own name in its FITS headers. Importing
  another M110 library's `Calibration/` folder (a backup, a second computer) files
  the masters back there, never as an object. Backups keep the library at every
  level.
- **Processing uses the right master automatically.** When an object has no
  calibration frames of its own, preparing it for Siril now picks one master per
  kind from its telescope's library: the dark with the same exposure, gain and
  binning and the nearest sensor temperature, the bias for that binning, and a
  flat only when exactly one fits the filter. The chosen files are linked beside
  the lights and the Naztronomy preset's calibration switches are turned on; the
  `next-steps.md` in the folder says which were used and why any were skipped.
  `m110-stack` does the same for the frames it is about to stack;
  `--no-calibration` turns it off. Your own `darks/`, `flats/` or `biases/` on an
  object always win, and an object shot on two different telescopes is never
  given one telescope's masters.

### Changed
- **"Reveal" now selects the file.** Revealing an image, a field guide or a dark
  opens Finder (or Explorer) with that file selected, instead of just opening its
  folder, and the menu item says "Reveal in Finder" on a Mac.
- **Siril frame selection is tuned per filter, and the same way everywhere.** The
  four quality filters measure different things, so M110 no longer sets one
  percentage for all of them: up to 500 frames roundness and star count keep 95%
  while wFWHM and background keep 98%, and above 500 all four keep 95%. The values
  come from stacking the same 767 M1 subs three ways: 95% on all four gave about
  3% better signal-to-noise than a tighter roundness cut with background and star
  count off, with stars the same to within 0.3%. Below 100 frames nothing is
  filtered. The Siril
  preset and `m110-stack` now use the same table, so an object no longer gets
  different frame selection depending on how you stack it. `m110-stack` picks the
  tier from how many frames cover each part of the sky, so a large mosaic isn't
  filtered as hard as a deep single field, and below 100 frames it no longer
  filters at all. New `--filter-round`, `--filter-wfwhm`, `--filter-bkg` and
  `--filter-nbstars` options (also available to the assistant) adjust one filter
  at a time.
- **M110 asks before replacing a Siril preset.** When new subs change what M110
  would suggest, or you have saved your own preset from Naztronomy, importing no
  longer re-tunes or silently skips the preset. A dialog lists what would change,
  per object. **Replace** moves the old file to `presets/archive/` and writes the
  new one; **Keep existing** leaves it alone, and M110 won't ask again until its
  suggestion changes.
- **The Dark column now follows the Seestar switching darks mid-capture.** Looking
  at more nights showed the telescope changes to a better-matched dark partway
  through a long capture once the sensor has cooled about 2.5 °C away from the one
  in use. The column (and `m110-stack`'s drift warning) now accounts for that, so a
  capture that switched shows each dark it used ("24.9→23.2→13.9 °C · Δ6.7") and a
  smaller, more accurate drift than before. Sessions pick this up on the next Sync.
- **Backups no longer carry Siril's `process/` scratch.** Siril rebuilds the
  converted, calibrated and registered frames in `process/` every time you stack,
  so there is nothing in it you can't get back by stacking again — but backups were
  storing it — about 40 GB on one real library. Every backup level now skips it,
  both the live folder and the
  copies already filed in past runs' `archive/` folders. Nothing is deleted from
  your library; your existing backups keep what they have until they're pruned.
- **Importing finished work leaves Siril's `process/` folder where it is.** It used
  to be moved into the run's `archive/` folder along with everything else, so every
  archived run kept a copy of a scratch folder you'd never open again. Now it stays
  put for Siril to reuse or clear: the Naztronomy script asks whether to delete it
  when you start the next run, and `m110-stack` clears it itself.

### Fixed
- **Importing finished work can no longer break a stack that is still running.**
  If you ran *Import finished work* while `m110-stack --run` was working in the
  same object, the import's clean-up moved the stack's working files into
  `siril/archive/`, and the next stage failed with only *"Registration failed"*.
  Nothing was lost — the files were all in the archive — but the run was. Now
  `m110-stack` marks the folder while it runs, and the import tells you a stack is
  running and to wait, without changing anything. Automatic processing prep and
  rejected-sub clean-up skip that object until the run is over. For a run you
  started in Siril itself, which leaves no mark, the import warns when Siril wrote
  to `process/` in the last few minutes and defaults to leaving the folder as it
  is. If a stack's working files do disappear mid-run, `m110-stack` now says so
  plainly, and says where they went if they were archived.
- **LP and Dwarf presets now name the right filter and telescope.** Every Siril
  preset said "No Filter (Broadband)" on a ZWO Seestar S50, including LP subs and
  Dwarf 3 captures, so SPCC calibrated colour for the wrong filter and
  `m110-stack` warned about the mismatch on every LP stack. LP jobs now say
  "LP (Narrowband)", and Dwarf 3 / Dwarf Mini captures get their own telescope
  with "Astro filter (UV/IR)" or "Dual-Band". Dwarf captures are also split into
  per-filter jobs by the filter in their FITS headers, as Seestar captures already
  were.
- **Calibration frames now reach every Siril job on a mixed-filter object.** They
  were linked once at the top of the processing folder, but the Naztronomy script
  looks for `darks/` next to the `lights/` it is run on, which for an object shot
  through two filters is a per-filter folder underneath. Each job folder now gets
  its own links.
- **Same-named folders no longer merge in the holding area.** Files from two
  source folders that share a name (say `dark/cam_0` and `flat/cam_0`) used to be
  held together under one name, and a file with the same name in the second
  folder was silently skipped. Each now gets its own group, named after its
  parent folder too (`dark_cam_0`, `flat_cam_0`).
- **No more sudden crashes when running M110 from source on Python 3.11.** The
  newest PySide6 (6.12.0, the Qt toolkit M110 is built on) has a bug that, on
  Python 3.11 only, slowly corrupts the interpreter until it aborts — sooner the
  more images it handles. M110 now refuses that PySide6 release on Python 3.11 and
  installs the previous one. The downloadable apps were never affected (they ship
  their own Python 3.12).
- **Importing a StackingWizard/AstroWizard finish now updates the object's
  processing status.** The stack StackingWizard made stayed in the `astrowizard`
  working folder, so an object like M32 kept showing "out of date" against an older
  stack, with the wrong frame counts. Importing a finish now also files that stack
  under `stacks/`, and M110 reads StackingWizard's frame count and write time, so
  the status, "in stack" and "+ new" numbers reflect it. (Objects you already
  imported need one more import to pick it up.)
- **Night plans no longer come up short or start late.** The planner chose its 30
  candidates from the ranking *before* checking what was up that night, so with the
  "Capture many" strategy (which ranks never-captured targets highest) the pool filled
  with out-of-season targets and the plan scheduled only a few late ones. It now picks
  from targets that are actually observable that night, so shallow in-season targets
  fill the time.

## [0.3.0-beta.8] - 2026-09-25

### Added
- **Back up to a local drive and the cloud at the same time.** The Back up window
  (Tools → Back up…) now has two tabs, **Local drive** and **Cloud**. Each has its own
  destination, what to back up, schedule and retention, and both can run
  automatically. When both are due, the local backup runs first and the cloud one
  right after. A summary at the top shows where each backup goes and when it last
  ran. Cloud backup used to be hidden behind typing an `s3://` address into the one
  destination field; the Cloud tab now names the providers it works with (Amazon S3,
  Backblaze B2, Cloudflare R2, Wasabi) and defaults to **Essentials**, which is
  everything except your raw light frames. Your existing backup setup carries over
  unchanged: a folder moves to the Local drive tab, a bucket to the Cloud tab.
- **Restore can read from either backup.** With both set up, Restore has a **From:**
  picker to switch between the local and cloud copies.

### Fixed
- The user guide and the first-run backup prompt pointed to a Library menu entry
  for Back up / Restore. It's under **Tools**.

## [0.3.0-beta.7] - 2026-09-21

### Added
- **`m110-stack` can say more while it works.** A run used to report its current
  stage once a minute and nothing else; the only way to see more was to `tail` the
  log in a second terminal. Now `-v` reports every 30 seconds, `-vv` every 10, and
  `-vvv` also streams everything Siril prints, live, with a `[mm:ss]` marker where
  each step begins. The default is unchanged, and `--heartbeat SEC` still sets an
  exact interval. The assistant's stacking skill knows the levels too, so the
  command it hands you can carry the one you asked for.

### Changed
- **An object's action buttons now sit below the picture and notes, and wrap.**
  Import finished work, Process in Siril, Reveal working folder, Stack in
  StackingWizard and Send to AstroWizard used to form one long row above the
  hero image. With every workflow available the row was wider than the pane, so
  the whole object view grew a horizontal scrollbar. The buttons now come after
  the hero and your notes, and flow onto as many lines as the pane's width needs.
- **Downloads are now named after the release they came from.** Every beta of
  0.3.0 shipped as `M110-0.3.0.dmg` (and likewise the AppImage and the Windows
  installer), so a Downloads folder holding more than one turned into
  `M110-0.3.0-4.dmg` with no way to tell which build was which. From the next
  release the files carry the full version — `M110-0.3.0-beta.7.dmg`,
  `M110-0.3.0-beta.7-x86_64.AppImage`, `M110-0.3.0-beta.7-setup.exe`. A final
  release keeps the plain `M110-0.3.0.dmg` form.

### Fixed
- **A Library on a network share now works from a Mac.** With the data folder on
  an NFS export (or any share that can't hold a file's extended attributes),
  macOS writes a hidden `._<name>` companion file beside every file it creates,
  and recent macOS versions do this for essentially every file. M110 treated those
  companions as real content: the app crashed before its window appeared, because
  the companion of the site profile was read as a settings file; importing from a
  telescope copied every frame and then failed while preparing the Siril working
  folder; and each session counted every frame twice. There is no mount setting
  that stops macOS writing these files, so M110 now ignores them everywhere it
  looks at the store, including backups, which no longer copy them. Reported in
  [#161](https://github.com/mjm1138/m110/issues/161).
- **A finished AstroWizard export named after its last step is imported again.**
  AstroWizard's save dialog offers the name of the step you are on, so accepting
  it and adding your own word produces a file like `…_og_AW23_final.png`. M110
  uses that `_AW23_` token to recognise AstroWizard's per-step autosaves and keep
  them out of the import preview, and it was hiding your export along with them:
  Import finished work found nothing, with no hint why. Now what *follows* the
  token decides. AstroWizard's own step names never contain a finished word, so a
  suffix that does (`final`, `finished`, `processed`, or whatever you have set in
  Preferences) is treated as your export. The rest of the chain stays hidden as
  before, including when the stack it descends from is itself named `…_finished`.
- **Syncing is fast again on a large Library.** The sync that runs at launch and
  whenever you come back to the window had grown with your collection: on a
  Library of about 42,000 light frames it took around 25 seconds, most of it
  spent working out whether each object's processing folder held anything to
  import. That check walked every frame in every working folder — including the
  hardlinked copies of your subs in the Siril and AstroWizard sandboxes — three
  times per object, just to ignore them. It now skips those folders outright,
  and the same sync takes a few seconds.

## [0.3.0-beta.6] - 2026-09-13

### Added
- **You can now back up to cloud storage — S3, Backblaze B2, Cloudflare R2,
  Wasabi or anything else that speaks the S3 protocol.** In **Tools → Back up**,
  type `s3://your-bucket/backups` as the destination instead of choosing a
  folder. A **Cloud storage** section appears for your endpoint URL (leave it
  blank for Amazon S3; it's what makes the cheaper providers work), region and
  keys — press **Test connection** to check them before backing up. Your secret
  key goes into your operating system's keyring, never into M110's settings file;
  if you already use the AWS command line, leave the fields blank and M110 uses
  the credentials you have. Backups work exactly as they do on a drive: files are
  stored once and named by their contents, so after the first backup only new
  files upload, and every backup restores on its own.
- **You can now choose how much of your Library goes to a backup destination.**
  A new **Back up:** setting offers **Everything** (unchanged, and still the
  default) or **Essentials** — everything except your raw light frames and
  archived processing runs. Light frames are around 99% of a Library's size, so
  Essentials is typically a few percent of the total: it's the difference between
  a cloud backup costing a couple of dollars a month and one that runs for days.
  Your journals, finished images, stacks, plans, presets and settings all still
  go. **Switching to Essentials doesn't delete anything you already have** —
  backups made before the change keep their light frames until they're pruned by
  your retention settings.
- **Restoring now tells you when a backup was made without light frames**, so an
  Essentials backup can't be mistaken for one that lost them.

- **StackingWizard can now stack straight from your library.**
  [StackingWizard](https://astrowizard.lukomatico.com/) stacks a night and hands
  the result to AstroWizard, and M110 now keeps its frames ready for it: tick
  AstroWizard under **Preferences → Processing workflows you use** and each object
  gets an AstroWizard folder containing your subs (as hardlinks, so no extra disk).
  **Stack in StackingWizard…** on an object opens the app with that folder
  revealed — point it there, and the stack it writes lands exactly where
  AstroWizard picks it up and where M110 imports your finish from.
  If you previously pointed StackingWizard at an object's **Siril** folder, its
  stack and AstroWizard's working files ended up in there. They're safe — nothing
  deletes them — but they belong in the AstroWizard folder; move them across and
  M110 will understand them.

### Added
- **The user guide is now published at [m110.space/docs](https://m110.space/docs/).**
  Every release keeps its own copy, and **Help → User guide** opens the one
  matching the version you're running. It used to open the latest development
  copy on GitHub, which is always ahead of the released app — so it could describe
  buttons and settings your build doesn't have yet. A link you save keeps working
  after later releases move on, and the changelog is there too.
- **M110 can now keep a limited number of past processing sessions.** Every time
  you import finished work, the run that produced it is archived inside the
  object's working folder — and until now those built up forever. On a real
  library that had reached 42 GB. **Preferences → Processing workflows you use →
  "Keep the last N processing sessions"** now bounds that.
  **If you already have an M110 library, nothing changes**: existing libraries
  default to "all", so no run you already have is deleted without you choosing
  it. New libraries start at 3. Either way the most recent run is never deleted,
  nothing is touched unless an import actually archived something, and anything
  you put in that folder yourself is left alone.
- **AstroWizard now appears alongside Siril in Preferences.** That section is now
  "Processing workflows you use" — ticking Siril means M110 prepares a working
  folder as you ingest; ticking AstroWizard means it offers to send a stack over
  and import your finish back. Both start on, including for existing installs.
- **Sending a stack to AstroWizard now opens it there.** Previously M110 could
  only reveal the folder and leave you to find the file — AstroWizard couldn't be
  handed one. Its 18 August release added that, so M110 now loads the stack
  directly. (It only works if AstroWizard isn't already running; if it is, quit it
  first or use Reveal folder.)
- **M110 now picks up work you finish in AstroWizard.** Send a stack over with
  "Send to AstroWizard", finish it there, and **Import finished work** finds your
  exports and files them into the object's Finished images — the same round-trip
  Siril has always had. Until now nothing looked in that folder, so a finish
  stayed stranded where you saved it. If both Siril and AstroWizard have
  something waiting, M110 asks which one you mean.
- **Importing an AstroWizard finish tidies up after it.** AstroWizard saves a
  separate file for every step you take — one real finish left 26 of them, just
  over 2 GB — and they were piling up in your library and going into every
  backup. Importing now sweeps that run into `astrowizard/archive/`, keeping the
  stack you handed over so you can pick it up again. Nothing is ever deleted, and
  you can choose to leave the folder untouched instead. Those step files are also
  no longer offered to you as things to import: only what you actually exported is.

### Fixed
- **A Seestar mosaic no longer creates a second copy of its object in the
  Library.** The Seestar names a mosaic with a space in the designation
  (`M 31_mosaic`), and M110 only recognised the spaced spelling for a plain
  capture. The mosaic's frames were filed under a separate **"M 31"** object with
  no coordinates, beside the real M31, and M31's totals left them out. Mosaics
  now resolve to their object however the scope spells it (a Caldwell-named
  mosaic such as `C 34_mosaic` files as its NGC object, too); a fresh import lands
  under `M31_mosaic`, and a store that already has the spaced folder keeps it.
  On your next sync the frames count toward M31 and the empty duplicate is
  removed from the Library. Nothing on disk moves.
- **A stack no longer fails because some frames wouldn't plate-solve.** If part
  of your set failed to solve — usually one rough night — `m110-stack` could give
  up with "Registration failed", even though the frames that *did* solve were
  perfectly stackable. (It depended on whether the frame Siril measures everything
  else against was one of the ones that failed, which is why it hit some runs and
  not others — one bad frame out of 114 was enough when it was that one.) It now
  carries on with those and tells you what it left
  behind, broken down by night, so you can see at a glance that (say) one session
  accounted for almost all of it. If you'd rather drop that night outright, it
  prints the exact `--exclude-night` to re-run with. When barely anything solved
  it still stops, because at that point it's more likely your setup than the sky —
  and it says which to check. Use `--min-solved` to set that bar yourself.
  (`--ssf` now writes one file per phase rather than one combined script, since
  running them as a single script is what caused this.)
- **`--exclude-night` and the other frame filters work again after a failed run.**
  If a stack failed and you re-ran it with `--exclude-night` to drop the bad
  session, M110 kept the working files from the failed attempt — and Siril reuses
  those rather than rebuilding them, so your exclusion was applied to nothing. The
  summary said "stacking 114 of 221 frames" while the stack quietly used all 221.
  Those working files are now cleared at the start of each run, and M110 says how
  much it freed. `--restack` still reuses them, which is what it's for.

### Added
- **Send a stack straight to AstroWizard.** An object's detail pane now has a
  **Send to AstroWizard…** button. It lists every stack you have for that object —
  from `stacks/`, your telescope's own in-app stacks, and anything fresh in the
  Siril folder — with how many frames and how much integration went into each, and
  links the one you pick into the object's `astrowizard/` folder. It's a hardlink,
  so it costs no extra disk, and nothing you already have is moved or changed.
  M110 records which stack it came from, so a later re-stack doesn't leave you
  guessing.
- **It knows which of your stacks is still linear.** AstroWizard starts from an
  unstretched image, and a `stacks/` folder usually holds your own saved steps
  alongside the stacker's output — often with the stretched one being the newest.
  M110 reads each stack's own processing history rather than guessing from the
  filename, shows you which are linear and which are already stretched, and
  preselects a linear one. You can still pick a stretched one; it just says so
  first.
- **Preferences → Processing tools now has a row per tool**, so you can point
  M110 at AstroWizard as well as Siril if either is installed somewhere unusual.
- **M110 can now stack your subs for you, without opening Siril.** A new
  `m110-stack` command measures a target's frames and tells you what it proposes
  before doing anything — how many frames, whether exposures or gain are mixed,
  whether it's a mosaic, how deep the coverage actually is, and the drizzle,
  rejection and weighting settings that supports, each with the reason. Nothing
  runs until you say so, because a large mosaic costs hours and over 100 GB. Then
  `--run` does the whole job and prints its progress as it goes, so a long stack
  never looks like a hang. It uses Siril underneath — stock commands, nothing
  reimplemented — so you need Siril installed, and the result lands where
  **Import finished work** already looks for it.
- **The AI assistant can plan a stack with you.** If you've connected an
  assistant, it can now measure a target and talk through the settings, then hand
  you the command to run. Ask it what a different choice would cost — "what if we
  skipped drizzle?" — and it recomputes the whole proposal, disk space included,
  rather than guessing. It also knows the awkward cases: mosaics, mixed exposures,
  and targets shot through more than one filter, which stack separately and are
  combined afterwards. It can't start a stack itself — it reads your frames'
  headers and proposes, nothing more.

### Changed
- **Backups now keep your processing history.** A backup used to skip each
  object's `siril/` working folder entirely, which also threw away the archived
  runs inside it — the stretched, cropped, star-removed and colour-calibrated
  intermediates from every past processing session. Those are hours of hand-work
  that nothing regenerates, and the finished image M110 imports for you doesn't
  carry them. They're now included, along with your hand-edited presets and
  anything a second tool has exported into its own folder.

  What's still skipped is the part of a working folder that only contains links
  back to your light frames. Those frames are already in the backup under the
  object's own `lights/` folder, so storing them twice would roughly **double**
  the size of every backup while adding nothing you could recover. On a 186 GB
  library the new material comes to about **39 GB (a 21% increase)**; including
  the links as well would have added 178 GB.

  Your next backup picks up the archived runs on its own — the run after that is
  back to normal incremental size. If your backup destination is tight on space,
  check it before the next run.

- **The log now records which data folder M110 opened, and why it picked it.**
  M110 chooses your data folder in a set order — the `M110_DATA_ROOT` environment
  variable, then the folder saved in Preferences, then the default location — and
  a folder saved in Preferences keeps winning on every launch until you change it
  again. Until now nothing said which of those had applied, so an app that opened
  an unexpected folder was a puzzle. The first lines of the log, and the crash
  report, now name the folder *and* where the choice came from.

### Fixed
- **A single frame with a bad pointing could wreck a stacking proposal.** If one
  sub carried a nonsense RA/Dec in its header — one frame in 744 on a real set,
  claiming the south celestial pole — M110 measured your sky coverage across that
  whole imaginary span. The target was reported as a mosaic when it wasn't, with a
  wildly overstated canvas and disk estimate, and mosaic-only settings proposed for
  it. Stray pointings are now ignored when measuring coverage, and called out so
  you know the header is wrong. Every frame is still stacked.
- **An object could say "up to date" while most of its frames weren't in the
  stack.** If you stacked and then kept shooting the same night, the new frames
  were counted as though they'd already been in the stack — so Processing showed
  nothing to do. One object had 285 frames captured, 79 of them in the stack, and
  still read "up to date". The same mistake inflated the rejection figure, because
  the frames that were never stacked were counted as rejected: that object showed
  72% rejected when the true figure was 5%. Both numbers are now worked out from
  the actual times the frames were exposed, so a night's new frames show up as
  waiting to be stacked. Your next Refresh corrects existing objects — nothing to
  reimport, and no images are touched.

## [0.3.0-beta.5] - 2026-08-18

### Added
- **You can now set aside subs you don't want stacked, without deleting them.**
  Move any frames you don't want — clouds, trails, bad focus — from an object's
  `lights/` folder into a folder called `rejected/` beside it (create it yourself;
  M110 won't make one for you). From then on those frames are out of the picture:
  they aren't linked into the Siril working folder, they stop counting toward the
  object's integration time and session totals, and — the part that makes this
  worth doing instead of deleting — **M110 won't copy them back off your telescope
  the next time you import.** Previously the only way to keep a bad sub out of a
  stack was to delete it, and the next import brought it straight back.

  The frames themselves are never touched: M110 only ever reads the names in
  `rejected/`, and removes the *link* to them from the working folder. If you
  reject frames for an object you've already prepped, the working folder is
  tidied up on the next sync. Change your mind by moving the files back.

  This is the groundwork for the planned Lights Table, where you'll be able to
  review and flag subs from inside the app instead of in a file manager.
  (Thanks to @devonjones — [#110](https://github.com/mjm1138/m110/issues/110).)
- **The Media library now has List and Grid views, like the rest of the Library.**
  Media used to be a plain stack of sections; it now gets the same treatment as
  your deep-sky objects — a grid of thumbnails with a tile-size slider, or a
  sortable list with a detail panel showing a large preview, the capture date,
  size and dimensions, plus Open, Reveal and Export buttons. There's a category
  filter, a Photos/Videos switch and a search box, and your choice of view is
  remembered.
- **Videos have thumbnails.** Your telescope saves a preview frame next to every
  clip, and M110 now uses it, so videos look like their contents instead of a
  filename. A small ▶ marks them apart from photos. Videos still open in your
  usual player — M110 doesn't play them itself.
- **Processed work stored alongside your videos is now visible.** Stacked lunar
  results saved into a video folder — including whole subfolders of output from
  tools like AutoStakkert — were invisible before, because Media only looked for
  video files in a video folder and never looked inside subfolders. It now shows
  every photo and video it finds, wherever it sits. FITS results get a rendered
  preview like everything else.
- **Tools → Clean up imported sidecars** removes the small duplicate thumbnails
  and `.avi.idx`/`.avi.txt` files that earlier imports copied into your Media
  folder. It shows you exactly what it will delete, nothing is selected until you
  choose it, and thumbnails a video depends on are never offered — they're the
  only preview frame those clips have.
- **Double-click the hero image to open it full-size.** The big image at the top of
  an object's detail pane now opens in the image viewer just like a gallery
  thumbnail does — and it opens *at that image*, so Prev/Next carry on through the
  object's other pictures from there. Previously the hero was the one image you
  couldn't click on to see it larger.
- **The menus have been reorganised into File, View, Library, Tools and Help.**
  Previously almost everything lived under a single "Library" menu — including
  Preferences, backups and publishing — which read oddly on Windows and Linux, and
  there was **no Exit command at all** outside macOS. Import and Publish now sit under
  File, backups and Preferences under Tools, and File → Exit closes the app. On macOS
  nothing moves out from under you: About, Preferences and Quit stay in the M110
  application menu where they belong.
- **A View menu switches panes from the keyboard** — Ctrl+1 to Ctrl+5 (Cmd on macOS)
  jump straight to Library, Overview, Planning, Import or Processing.
- **About M110 now tells you whether an update is waiting.** Open it and it checks in
  the background, then shows either "You're up to date" or the newer version with a
  Download link. It re-checks each time you open it, and never counts against the
  daily launch check.

### Changed
- **Working out your priority targets is about 10× faster** — on a Messier-sized
  list it went from roughly 23 seconds to under 3. This is the calculation behind
  the Planning page's target ranking, which runs in the background the first time
  you open Planning each day and whenever you press **Recompute**. M110 was working
  out sunset and sunrise separately for *every single target*, over and over, even
  though the sky gets dark at the same time no matter what you're pointing at. It
  now works each night out once. Same numbers, same rankings — just far less waiting.
  The saving grows with the size of your goal lists: the more targets you track, the
  more repeated work this removes.
- **The interface is tighter and closer to the way Mac apps look.** Text fields,
  drop-downs, the navigation rail down the left, table rows and the List/Grid/Feed
  buttons all carried more padding than macOS uses, which made everything feel
  chunky and fitted less on screen. They've been measured against the real system
  controls and trimmed — a table shows more rows, the nav rail is slimmer, and
  headers use the smaller text macOS uses for them. Buttons and the body text were
  measured too and left alone: they already matched the system. Spin boxes also get
  their up/down arrows back — they'd been reduced to a pair of dots.
- **The M110 mark has moved to the bottom of the sidebar**, just above the status bar,
  and **clicking it opens About** — so the version and update status are one click
  away from anywhere in the app. The sidebar now reads as a single panel, with its
  divider running the full height of the window.
- **The status bar no longer leads with a captured/total count.** The Library page
  already shows that tally in context; in permanent chrome it was noise. The status
  bar now shows where your data lives, plus whatever an in-progress operation
  (syncing, backing up) has to say.
- **Saved field guides are now managed by right-click instead of a row of buttons.**
  Double-click a guide to open it, or right-click for **View**, **Reveal in file
  manager** and **Delete** — the same way object actions already work everywhere
  else in M110. The three buttons in every row are gone: *View* only repeated the
  double-click, and *Delete* sat a few pixels from it looking exactly the same.
  The list is quieter and the titles get the space back.
- **The backup window's "Cancel" button now says "Close" unless you've changed
  something.** After running a backup, "Cancel" suggested it would undo the backup
  you'd just taken; it never could. It now reads "Cancel" only while you have
  unsaved changes, and **Save** is greyed out when there's nothing to save.
- **The placeholder observing site is now a named landmark.** A brand-new data
  folder starts with its location set to Boulder Public Library, Colorado,
  rather than an unlabelled set of coordinates — so it's obvious it's a
  placeholder waiting for your own site. Set yours in **Planning → Manage site
  profiles**; existing data folders are untouched.
- **The AI-assistant connection now uses the current version of the MCP standard
  library.** M110 had been held on the previous major version, which upstream now
  only patches for security. Nothing changes in how you connect an assistant, what
  it can see, or what it can do — the tools, skills and the read-only guarantees
  are identical, and existing client configurations keep working unchanged. Two
  small improvements came with it: skill documents are now correctly labelled as
  Markdown when an assistant reads them, and a mistaken tool argument produces a
  clearer message naming the tool and the argument.

### Fixed
- **Lunar and planetary photos were squashed in the Media view — the Moon showed
  as a wide oval.** Media thumbnails were being stretched to fill a square instead
  of keeping their proportions, so a tall 1080×1920 frame was flattened by nearly
  half. Planets were hit the same way; the subject was just small enough that it
  was hard to tell. Thumbnails now keep their shape.
- **Every lunar and planetary photo appeared twice in Media.** Imports were
  copying in the small preview thumbnail your telescope writes beside each photo,
  and Media listed it as a separate picture — so each shot showed up once
  full-size and once as a small, soft duplicate. Those duplicates are no longer
  imported or listed, and the clean-up tool above removes the ones already there.
- **The List/Grid buttons drifted apart in the Media view.** In Media they were
  drawn as two detached buttons with a gap between them, instead of the single
  joined control they are everywhere else — the pair was being stretched to the
  width of the four-button deep-sky version.
- **The close button on a media file's details showed an empty box.** The ✕ was
  squeezed out of a button too narrow to hold it. It's now the same flat ✕ the
  object detail panel uses.
- **The ✕ on an object's details did nothing in Map view.** Closing the panel
  worked in List and Grid but not on the sky map, where the panel stayed open
  with the object still ringed on the chart.
- **The Library's list and detail panels no longer butt into the divider between
  them.** Both sides of the divider — and the **Play · Reveal · Export** buttons
  under a media file's details, which sat hard against it — now have a little
  breathing room, in the Media and deep-sky views alike.
- **Buttons in table rows were cut off.** Most visibly in Planning → *Saved field
  guides*, where the row read "View · Revea · Delete" with the tops and bottoms of
  the buttons shaved off, at any window size. The same thing was happening more
  subtly elsewhere: the Import holding area's **Discard** button was a few pixels
  short, and the object pickers in both import previews were squeezed vertically.
  Rows are now measured against the controls they actually contain, so nothing is
  clipped — and the holding area's columns size themselves rather than relying on
  fixed widths that went stale whenever a label changed.
- **"Reveal in file manager" on a saved field guide opened the file instead.** It
  handed the guide to whatever app opens Markdown rather than showing you the
  `Plans/` folder.
- **M110 could quit unexpectedly when you closed the backup window.** If the
  window was still checking the destination — likely on an external drive or a
  network share, where that check takes a moment — closing it crashed the app
  outright rather than just closing. The same fault was present in the restore,
  publish and export windows when closing one just as its operation finished.
- **The backup window could refuse to save a corrected destination.** If you fixed
  the backup folder with **Browse…**, the **Save** button stayed greyed out, and the
  only way to enable it was to change some unrelated setting as well. Picking a
  folder now counts as a change, as it always should have.
- **The backup window can no longer erase your backup folder.** Saving with the
  destination box empty used to write the empty value straight over the folder you'd
  configured — silently leaving you with no backups. An empty box is now treated as
  "not entered" and your saved folder is kept.
- **The backup window opened too short, squashing the settings together.** The
  three retention fields overlapped each other by a few pixels, and the window
  couldn't show what it contained. It now opens at the size it actually needs, and
  those three fields line up in a column instead of each sitting at its own
  position.
- **The numbers in the backup window were cut off.** In *Back up Library*, the
  backup interval, "keep newest" and "keep at least … GB free" fields showed their
  values with the tops and bottoms of the digits sliced away — "100" was barely
  readable. They're now given enough room, in that window and anywhere else a
  crowded layout could have squeezed an input field.
- **A missing "&" in the backup window.** The *Automation & retention* section
  heading read "Automation  retention".

## [0.3.0-beta.4] - 2026-08-11

### Added
- **Backups now work properly on destinations that can't share files between
  backups** — many network drives, appliance NASes and exFAT disks. Previously M110
  stored a *complete copy* of your library on every single backup there, without
  saying so. It now recognises such a destination and switches to **pooled backups**,
  which store each file once and give each backup a small index of what it contained:
  the same "only what changed" saving, without needing anything special from the
  drive. As before, every backup can be restored on its own, at any age — there's no
  chain of older backups to keep intact.

  On destinations that *can* share files, nothing changes: **mirrored backups stay
  the default**, because a backup that's simply your files in dated folders can be
  restored with no software at all, and that's worth keeping. You can pick either
  from the backup window, and switching never strands backups you already have —
  both kinds stay listable, verifiable and restorable side by side.

  Because a pooled backup stores files under content-derived names, it also writes
  its own way back out, next to the data: a browsable copy of the newest backup
  (where the destination allows it), an `INDEX.tsv` listing every file in plain text,
  and a `restore.py` that rebuilds your files with nothing but a standard Python
  install — no M110 needed. See the [backup guide](docs/backup.md).

### Changed
- **The backup window now tells you what your destination can do, before you back up.**
  Some destinations — exFAT drives, certain network shares and appliance NASes — can't
  share files between backups, which means every backup stores a *full copy* of your
  library instead of just what changed. M110 could only mention this after a backup had
  already run. It now checks when you pick the folder and says either "Unchanged files
  are shared between backups" or warns that every backup will be a full copy, along with
  how much room is left. The restore list marks any backup that was stored as a full copy.

### Fixed
- **M110 could crash while you were looking at an image.** If a background sync
  finished while an image viewer or a right-click menu was open, M110 rebuilt the page
  underneath it and quit with a segfault the moment you closed the viewer. The most
  likely way to hit it: come back to a window you'd left in the background (which
  starts a sync), double-click a thumbnail, and browse for a while. Syncs now wait for
  any open dialog or menu to close before refreshing the page, and viewers and menus
  no longer open in a way that lets a refresh pull the ground out from under them.
- **The backup window could hang while you typed a destination path.** It re-read the
  whole backup folder on every keystroke; on a slow or disconnected network share that
  froze the window. It now checks once, after you finish typing or pick a folder.
- **The "keep at least this much free space" retention rule deleted too much.** Once
  the destination dropped below the threshold, a single pass queued *every* backup but
  the newest for deletion instead of removing them one at a time until there was
  enough room. It now frees space incrementally and stops as soon as the threshold is
  met.

## [0.3.0-beta.3] - 2026-07-30

### Fixed
- **The Mac app launched with no menu bar** (and no Dock icon, and no entry in Force
  Quit): the packaged bundle was marked as a *background* app. That flag was set
  automatically because M110 ships a second, headless executable — the assistant's
  connector, which by nature has to be a console program — and the packaging tool
  applied its console setting to the whole app. Affected 0.3.0-beta.1 and
  0.3.0-beta.2 on macOS; b1 crashed before a window appeared, so b2 is where it
  became visible.

## [0.3.0-beta.2] - 2026-07-30

### Fixed
- **0.3.0-beta.1 wouldn't start.** The packaged app crashed on launch with a
  `FileNotFoundError` about `constellations.json`: the installer carried the sky-map
  chart library's code but not the star and constellation data it loads, and because
  the Library draws the map while the window is being built, that failure took the
  whole app down before it appeared. The data is now bundled. Two follow-ons so this
  can't be fatal again: the sky map now reports *any* problem loading its chart
  library as "the map is unavailable" — the same graceful path as not having it
  installed — instead of letting the error escape, and the Linux and Windows
  installers now ship the chart library too (0.3.0-beta.1 had it on macOS only, so
  the Map view was simply absent there).

## [0.3.0-beta.1] - 2026-07-30

### Added
- **A sky map in the Library.** A fourth view — List · Grid · Feed · **Map** — plots your
  collection on a star chart, so you can see where everything you've shot actually sits and
  which parts of the sky are still empty. Markers use the same colors as the status chips
  elsewhere (green for a deep stack, amber for an initial capture), so a season's work reads
  at a glance. Click an object to open it; scroll to zoom, drag to pan, double-click to
  reset. Search and the catalog filter narrow the map exactly as they narrow the list, and a
  northern/southern toggle appears only if you've shot something far enough south to need
  one. **Filter to a goal and the rest of that list joins the chart in grey**, so you can
  see your progress against it — the gaps are the point. Hovering an object shows its hero.
  If a filter matches nothing you still get the sky, with a line saying why it's bare
  rather than an empty panel. Objects with no known coordinates — combined capture targets like `M42_mosaic`, or
  anything unidentified — are listed under the chart rather than quietly left off it.

  **With thanks to [Devon Jones](https://github.com/devonjones)**, who wrote
  [Uranometria](https://github.com/devonjones/uranometria) — the open-source star-atlas
  library that draws these charts — proposed the integration, and shaped the library to fit
  M110. The charts you see are his work; M110 supplies the objects and paints the markers.
  Uranometria is credited in **Help → About M110**, and is an optional component: without it
  the Map view explains what to install rather than failing.

- **The assistant can hand you a saved plan.** Ask it to plan a night and then save
  the field guide, and M110 shows a "from the assistant" bar with a Review button —
  accept, and the plan lands in your Plans folder like any other. Changes it suggests
  (a pinned target, a tuning tweak) queue up the same way, so you no longer have to
  copy-paste anything out of a chat.

  Applying a suggestion re-checks it against your library *as it is now*. If you've
  shot, imported and refreshed since it was suggested, M110 tells you what changed and
  shows the updated ranking before you commit.

  **The assistant still can't change your library.** It can only ever *add* a file to
  one staging folder — it cannot modify or delete anything you made, and nothing takes
  effect until you accept it. If you'd rather skip the review step for plans,
  Preferences → AI assistant has a toggle to let them save directly.
- **Connect Claude to M110.** Preferences → *AI assistant* → **Connect Claude Desktop**
  wires your existing Claude Desktop (or Claude Code) to your library. You can then ask
  it things like "what should I shoot tonight?", "why is M101 ranked above M13?", or
  "critique my M51" — and it answers from *your* data: your site, your horizon and light
  dome, your capture history, your priority ranking. It can also show you the night's
  schedule and hand you a field guide.

  Two things worth knowing. **It cannot change your library**: it can look, and *suggest*
  changes — new tuning weights, a pinned target, a journal entry — but it cannot alter or
  delete your files, your library, or your settings. The most it can do is add a file to
  one staging folder, and nothing takes effect until you accept it. Suggestions come with
  the ranking M110 itself computes for them, so you can see the effect before deciding,
  and you apply them in the app. And **your data goes to whoever you connect**: object notes, capture
  history and image data are sent to whatever AI model that client uses. M110 tells you
  this before it writes anything, and Disconnect removes it again.

  You bring your own client and your own account — M110 never handles an API key.

### Changed
- **The Library's catalog filter lists the catalogs you've set as goals**, rather than every
  catalog M110 ships. Picking one you weren't working and getting an empty view was a dead
  end — and since most Messier objects also belong to one of the Popular lists, the full list
  was mostly noise. Turn a catalog on under **Overview → Manage goals** to filter by it.
- **The security policy now describes what actually leaves your machine.**
  [`SECURITY.md`](SECURITY.md) lists every network call M110 makes and when it runs,
  covers the AI assistant (what a connected client can see, and the narrow limits on
  what it can write), and is straight about publishing to GitHub Pages uploading your
  images. It previously described a version of M110 that only ever exported to a local
  folder.
- **Enrich online explains what it sends.** The confirmation now says it sends each
  object's name to Simbad, instead of referring to an "optional `online` extra" —
  packaged builds already include it, so that was jargon that told you nothing about
  the privacy question you were being asked.

### Fixed
- **Mosaic folders and catalog-number folders now count toward the right object.** A capture
  folder named for *how* you shot it (`M42_mosaic`, `NGC 7000_mosaic`) or by a catalog number
  (`C 6`) was being treated as an object in its own right instead of as frames of M42, NGC
  7000, and NGC 6543 — so those captures got a placeholder Library entry with no coordinates,
  no catalog details, and no place on the sky map. Worse, it was self-sustaining: once the
  placeholder existed, the folder kept matching it. M110 now strips the capture decoration
  and resolves catalog numbers through catalog membership. **Your integration times and
  session counts for the affected objects will change after the next refresh** — those frames
  now count where they belong. **The old placeholder entries are cleaned up for you** on the
  next refresh: an entry that no capture folder points at any more, whose name resolves to
  another object in your Library, and that you haven't written notes on, is removed — it was
  an empty duplicate of the object that now holds its captures. Anything you annotated, and
  anything nothing took over (a genuinely off-catalog target), is left alone. Only the
  Library index is touched; no captures, renders or journals are moved or deleted.
- **A mosaic no longer inflates an object's integration time.** Frames shot as a mosaic
  can't be stacked with a single-frame capture of the same object, so adding the two
  together claimed a depth no single stack had — and could push an object to **Deep Stack**
  when neither framing got there on its own. An object's integration is now its plain
  capture, with any mosaic listed beside it on the object page as tracked separately. An
  object you've *only* ever shot as a mosaic still counts that mosaic as its capture, and
  combined targets like `M81 M82` are unaffected — those frames really do contain both
  objects. **Some integration times will drop after the next refresh**; nothing on disk
  changes, and the hours are still shown, just not added together.

- **A mosaic of something off-catalog is filed under the object, not the framing.** Importing
  `Foo_mosaic` for a target M110 doesn't recognise created an object called "Foo_mosaic" — so a
  later plain capture of Foo became a *second* object, splitting one target's frames in two.
  The object is now "Foo", however you framed it.
- **Markarian's Chain can be charted and planned.** As a chain of galaxies rather than a
  single object it has no catalogued position, so it had none — which kept it off the sky
  map and out of session planning. It now carries a hand-set centre (the midpoint of the
  chain, between M84 and NGC 4477), approximate by nature but enough to point at.

### Removed
- **The bundled Siril/Seestar workflow playbooks have been removed** pending replacements
  written against citable sources. They were never actually shown anywhere in the app —
  M110 selected which ones applied to a target but never displayed them — so nothing you
  used has gone away. They were withdrawn rather than edited because they had drifted into
  being personal notes rather than a guide: they carried the author's name and location,
  referenced a developer-only document, assumed one specific observing site's conditions
  without saying so, and one of them was a dated weather forecast. Your Siril working
  folders are unaffected and still get their `next-steps.md`.

## [0.2.0-beta.8] - 2026-07-22

### Fixed
- **"Reveal in file manager" on a `.fit` now shows the `.fit`.** Because M110 can't display
  a FITS directly, gallery tiles show a generated preview of it — and Reveal, Open, and
  Export were all acting on that preview instead of the real file. Reveal opened M110's
  internal renders folder, and **Export for sharing quietly exported the small preview
  rather than re-rendering the FITS at full resolution**. All three now act on the actual
  file. (Takes effect after the next automatic refresh, i.e. your next launch.)
- **A stack of just one object no longer stands in for a combined target.** If you shoot a
  pair together — an `M81 M82` folder, say — and one of your stacks covers only *one* of
  them, M110 no longer treats it as the pair's latest stack. It was measuring that stack's
  frame count against everything you'd ever captured of the pair, which produced a wildly
  inflated "rejected" percentage. M110 now reads the object name recorded inside the file by
  the telescope, and prefers a stack that covers the whole target.
- **The Processing page was reading the wrong stack, so "In stack", "+ new" and rejection %
  could be badly off.** When an object had more than one stack on disk, M110 picked the one
  with the newest *file date* — but copying a file updates its file date, so a stack you
  re-copied recently could look newer than the one you actually made last. On one target in
  testing this showed **In stack 118 frames (0:39)** when the real latest stack had **393
  (2:23)**, and claimed **417 new frames waiting** when only 123 were. M110 now picks the
  stack by the date **written inside the file by the stacker**, which is what it was already
  using to decide which frames count as new. If you've been seeing a reprocess backlog that
  didn't look right — or targets stuck on "out of date" that you know you'd already
  reprocessed — this was why. **Your numbers will change after the next refresh, and some
  targets may correctly drop to "up to date".** Nothing on disk is touched; only the
  reported figures change.

## [0.2.0-beta.7] - 2026-07-21

### Added
- **Export finished images sized for web sharing.** Right-click any image in an object's
  gallery — or the hero image — or use the new **⤓ Export…** button in the full-screen
  image viewer, then **Export for sharing…** to save a copy under a size limit you set (for
  Reddit's 20 MB cap, say), or with **No maximum**. It preserves as much quality as it can:
  by default it stays **lossless** (a finished 16-bit PNG typically drops well under 20 MB
  just by converting to 8-bit, at full resolution) and only reduces resolution if it has to;
  or pick **Keep full resolution** for a high-quality JPEG. A standard Save dialog opens with
  a suggested name like `M42-20mb-20260721.png` that you can rename, and lets you choose
  where the file goes.
- **Three "Popular" goal lists, curated by popularity and matched to your gear.** New
  bundled goals you can turn on from **Overview → Manage goals**: **Popular: Deep (S50)** —
  small, faint, detailed targets that suit the S50's deeper aperture and narrow field;
  **Popular: Widefield (S30 Pro / Dwarf 3)** — big showpiece nebulae that need a wide frame
  (North America, Veil, Heart & Soul, Andromeda…); and **Popular: Bright & Easy (S30 / Dwarf
  Mini)** — bright, forgiving crowd-pleasers that reward a short session. Each list spans all
  four seasons and reaches well beyond Messier. To support them, four iconic targets were
  added to the object reference: the **Pelican**, **Horsehead**, and **Elephant's Trunk**
  nebulae, and the second half of the **Double Cluster** (NGC 884).

### Changed
- **Importing a Siril project keeps your Naztronomy preset.** If the folder you import
  already contains a `naztronomy_smart_scope_presets.json`, M110 carries it into that object's
  processing sandbox instead of generating a fresh default — so your saved stacking settings
  come across with your data. (Part of importing existing Siril projects — issue #57.)
- **Processing prep now sets up your calibration frames too.** When an object has darks,
  flats, or biases, M110 links them into the Siril working folder right beside the lights (at
  no extra disk space) and turns on the matching options in the generated Naztronomy preset, so
  the script calibrates by default. Previously only lights were set up, so an imported project's
  calibration frames were left behind. (Groundwork toward importing existing Siril projects —
  issue #57.)
- **Import recognizes existing Siril project folders.** If you already keep your captures in
  Siril-style project folders — `M51/lights`, `M51/darks`, `M51/flats`, `M51/biases` — you can
  point import at the folder that holds them and M110 pulls each project in as one object,
  without you reorganizing anything. A stack or finished image Siril left loose beside those
  folders now lands in the right place (`stacks/` / `finished/`) instead of the holding area; a
  `M63_sub` folder imports as **M63**; and a folder of loose subs named after a catalog object
  (with no `lights/` subfolder) is recognized by its name. (Thanks to @devonjones — issue #57.)
- **Overview's "Priority targets" no longer says the prioritizer is "coming."** The
  automatic target ranking has shipped — it lives on the **Planning** page. The
  caption on Overview now explains that this section shows the targets you've
  *pinned*, and points to Planning for the automatic ranking.

### Fixed
- **"Import finished work" now finds the stacks and renders you've sorted into folders
  yourself.** If you saved your Siril stack into a `stacks/` folder and your finished image
  into a `finished/` folder — instead of leaving them loose for M110 to sort — import used
  to pick up only files whose *names* contained a word like "processed" or "final." A
  plainly-named `.fit` stack was skipped, and often only the `.jpg` came through. M110 now
  trusts the folder: anything in `stacks/` is treated as a stack and anything in `finished/`
  as a finished image, whatever it's named. (Thanks to @devonjones — issue #85.)
- **Checkboxes and radio buttons are visible in dark mode.** Their empty (unchecked)
  boxes and circles were drawn by the native macOS control style and came out almost
  invisible against the dark background, so some options were hard to spot — for
  example in Preferences, the Publish and Backup dialogs, and the new export dialog.
  They now have a clear outline in both light and dark themes.
- **No more rare crash when quitting while thumbnails are still loading.** M110 decodes
  gallery/row thumbnails on background threads; if you quit the app while one was still
  in progress, the decode could run as the window tore down and crash. The app now waits
  for in-flight thumbnail work to finish first. (This also fixes intermittent
  test-suite failures in CI, which were the same race.)

## [0.2.0-beta.6] - 2026-07-19

### Changed
- **"Enrich online" is no longer offered when only the filter is unset.** The capture
  *filter* was counted as missing metadata, so objects that otherwise had everything would
  still offer online enrichment and then report "nothing to add" — because no catalog knows
  which filter you shot with. Filter is no longer treated as a fillable gap, so enrichment
  is only offered when there's actually a field a lookup could provide.

### Fixed
- **Planning and priority ranking work in the installed app.** In the packaged builds they
  failed with *"astronomy engine unavailable"* (the ranking) or no usable plan — because the
  astronomy library (astropy) wasn't fully bundled: its unit-parser tables were missing, so the
  very first calculation at startup errored out. Those files are now included, and planning,
  tonight's observability, and the priority ranking all compute again. (Thanks to @devonjones —
  issue #75.)
- **"Enrich online" / "Look up online" work in the installed app (for real this time).**
  Beta 5 bundled the Simbad lookup library (astroquery), but it still failed to start because
  the same astropy pieces above were missing **and** astropy's version record wasn't included
  (astroquery reads it at launch). Both are now bundled, so online enrichment actually runs.
  (Thanks again to @devonjones — issue #74.) If online lookup ever fails again, M110 now writes
  the underlying reason to its log so it can be diagnosed instead of just showing "not available."
- **Online lookups no longer crash with an "int too large" error on Windows.** Once enrichment
  ran, a Windows-specific quirk in how Simbad results were fetched (a large ID value that
  Windows couldn't handle) made every lookup fail with *"OverflowError: Python int too large to
  convert to C long."* M110 now fetches results in a way that avoids that value entirely, so
  Enrich online and Add-object lookups work on Windows too. (Thanks to @devonjones.)
- **The About box shows the version you actually installed.** Installing a new beta *over* an
  older one on Windows could leave the old version's record behind, so Help → About reported an
  earlier beta (some users saw 0.1.0-beta.1). The Windows installer now fully replaces the app
  on upgrade, and M110 reads its version from the running code rather than a leftover record —
  so the number is always right. (If you hit this, a clean reinstall also fixes it.)
- **Unavailable right-click menu options now look disabled instead of dead.** When a
  menu entry doesn't apply — e.g. **Fill in missing metadata** / **Enrich online** on an
  object that already has complete details — it's now clearly greyed out, rather than
  looking normal but doing nothing when clicked. (A styling gap meant disabled items in
  M110's menus kept full-strength text; they're now dimmed like disabled buttons.)

## [0.2.0-beta.5] - 2026-07-19

### Fixed
- **A re-processed image with the same filename is no longer silently lost on import.**
  When you *Import finished work* and a file has the **same name** as one already in
  `finished/` (or `stacks/`), M110 used to skip it — and then the cleanup step swept your
  new version into the sandbox's `archive/` folder, so an improved re-process could seem to
  vanish. Now: if the incoming file is **identical** it's skipped (a true duplicate), but if
  it's **different** it's imported alongside the old one under a numbered name (e.g.
  `M42-2.png`), so nothing is lost. The import preview shows exactly what will happen.
- **"Enrich online" and "Look up online" now work in the installed app.** These
  Simbad lookups (fill in an object's type/magnitude/size/coordinates, or look up a new
  object you're adding) depend on a library (astroquery) that the packaged builds weren't
  shipping — so clicking them just showed an error telling you to `pip install` something,
  which isn't possible in an installed app. The packaged macOS/Windows/Linux builds now
  bundle it, so online enrichment works out of the box. (Thanks to @devonjones for the
  report — issue #64.) If a build ever still lacks it, the message now says so plainly
  instead of pointing at an impossible install command.
- **The Sessions "Mount" column now shows your real EQ / Alt-Az mode.** It used to be a
  guess based on a fixed calendar date, which was only ever right for the developer's own
  telescope — everyone else's sessions could be mislabeled. M110 now reads the actual mode
  recorded in each capture's file (both Seestar and Dwarf 3 record it), and only falls back
  to a date guess for older files that predate that recording.
- **Planning tells you the truth when it can't run.** If the astronomy calculations fail
  to start, *"Plan a night"* now says the astronomy engine isn't available (and records the
  details in the log for a problem report) instead of the misleading *"No astronomical
  darkness for that night here"* — which now appears only when it's actually true (a
  high-latitude summer night with no real darkness). The priority-ranking status likewise
  says when it's running in a **degraded** mode rather than reporting "up to date". This
  makes a broken-astronomy situation obvious instead of silent.
- **Session planning works in the installed app again.** In the packaged builds (macOS,
  Windows, and Linux), the whole Planning pane was quietly broken: **"Plan a night"**
  always reported *"No astronomical darkness for that night here"* even in the middle of
  summer, and **Recompute** finished almost instantly and produced only a generic ranking
  (no season/tonight information, nothing hidden as "not up tonight"). The cause was that
  the astronomy library M110 uses (astropy) wasn't being bundled completely — one of the
  physical-constants modules it loads on demand was left out, so every sky calculation
  failed silently. All of astropy is now bundled, and planning computes real twilight,
  moon, and observability again. (Running from source was never affected.)

## [0.2.0-beta.4] - 2026-07-18

### Fixed
- **"Process in Siril" no longer crashes Siril's scripts (macOS).** Launching Siril from
  the packaged M110 app could make Siril's Python scripts abort on startup with a "two sets
  of Qt binaries" error — M110 was leaking the location of its own bundled Qt to Siril, and
  Siril's scripts (which use their own Qt) loaded both at once. M110 now hands Siril a clean
  environment, so its scripts run normally.

## [0.2.0-beta.3] - 2026-07-17

### Added
- **Process in Siril, in one click.** Right-click an object (or use the button on its
  detail page, or right-click a row on the Processing page) → **Process in Siril** and
  M110 launches Siril already pointed at that object's working folder — no more browsing
  to the right directory yourself. M110 finds Siril automatically in the usual place;
  if it's installed somewhere else, set the path under *Preferences → Processing tools*.
  When Siril can't be found, M110 offers to open the working folder instead. **Quit Siril
  when you finish an object** — M110 sets the working directory only as Siril starts, so
  if Siril is already open it won't switch to the next object's folder. (See the
  [processing guide](docs/processing.md).)
- **"Open in…" for gallery images.** Right-click any image on an object's page to **Open
  in default app** (your usual image viewer/editor) or **Reveal in file manager**.
- **"Reveal working folder" on an object.** The object detail pane now has a button that
  opens that object's Siril processing folder (`Images/<target>/siril/`) directly — so
  you can set Siril's *working directory* to the right place instead of hunting for it.

### Fixed
- **Windows: the app no longer crashes on launch.** The Windows build was missing the
  time-zone database that the planning features rely on, so it quit immediately with a
  `zoneinfo` / `tzdata` error before the window ever appeared. The database is now bundled
  in the build. (Thanks to @devonjones for the report — issue #56.)
- **Processed images saved in the wrong folder are now picked up.** If you set Siril's
  working directory to the object folder (`Images/<target>/`) instead of its `siril/`
  sub-folder, your finished renders and stacks used to be invisible to *Import finished
  work*. M110 now also scans the object folder as a fallback, so that easy mistake no
  longer strands your processing output.
### Changed
- **Priority targets now default to what's actually up tonight.** The Planning page's
  priority list has a new **"Visible tonight"** checkbox (on by default) that hides
  objects out of season for tonight — so winter/spring targets like M44, M97, or M42 no
  longer sit near the top of a July list. Uncheck it to see the full ranking when you're
  planning a future date.
- **"Plan a night" respects the Targets number.** The night sequencer now schedules
  roughly the number of targets you ask for, gives each one its **full slot** rather than
  cutting a primary short, and **never schedules a slot under 30 minutes** — no more
  10-minute stubs that a slew and autofocus would eat whole.

### Added
- **Weight object types in your priority ranking.** Planning → *Tuning weights* gains
  **Galaxies / Globular clusters / Open clusters / Nebulae** controls — turn galaxies and
  nebulae up and clusters down (or vice-versa) to shape what gets prioritized in a
  cluster-heavy catalog like Messier.

## [0.2.0-beta.2] - 2026-07-15

### Added
- **Publish straight to GitHub Pages.** *Library → Publish / share* can now deploy your
  site to a GitHub repository instead of only writing a folder you host yourself. Enter
  your repository as `owner/repo`; M110 uses the `git` and GitHub sign-in you already
  have, so no passwords or tokens are handled by the app. Your site lands at
  `https://<owner>.github.io/<repo>/`, and the success dialog links straight to it.
  Uploads happen in the background with real progress, and **Cancel** stops them
  cleanly. See the new **[Publishing guide](docs/publishing.md)** for the one-time
  repository and SSH setup.
- **Choose how uploads work.** *Replace the site each time* (the default) keeps the
  repository small forever but re-uploads everything on each publish; *Upload only what
  changed* makes re-publishing a large gallery take seconds, at the cost of keeping
  every superseded image in the repository's history.
- **Save your publish settings without publishing.** Change what's included, the site
  title, or the destination, and keep it for next time — no export required.

### Changed
- **Published galleries now show your finished images only**, by default. Working files
  (Siril stacks and other by-products) no longer go on the public site — they were the
  bulk of its size and upload time. A control under *Image galleries* lets you publish
  **finished + your telescope's in-app stacks**, or **everything**, if you'd rather.
  Images you've marked *finished* by right-clicking always publish.
- **The published Processing page now mirrors the app's** — a *Ready to import* group at
  the top, no clutter from fully-processed targets, and the same Target / Rejected /
  Latest stack / Notes columns you see in the window.

### Fixed
- **Re-publishing removes what you've excluded.** Unchecking a section or narrowing your
  galleries used to leave the old pages and images behind in the output folder — and if
  you were deploying them, they kept getting uploaded even though nothing linked to them.
  The published site now always mirrors your current selections.
- **The Processing queue sorts by "+ new" first**, so the targets with the most
  unstacked frames are on top — and when you pick a different sort, it now survives
  clicking away from M110 and back.
- **The update check works on a clean install.** A dependency it needs at runtime wasn't
  declared, so in a fresh environment the check could silently do nothing.

### Security
From an internal threat-model review of M110's real attack surface — the files you
import. Full assessment in
[`docs-archive/SECURITY_ASSESSMENT.md`](docs-archive/SECURITY_ASSESSMENT.md).
- **A crafted capture file can no longer write outside your data folder.** An object name
  read from a FITS `OBJECT` header (fully attacker-controlled in a hand-made file), or a
  source folder name, flowed into the destination path unsanitized. Object names are now
  reduced to a single safe path segment, and the importer — the only code that writes
  into your library — hard-refuses any operation resolving outside your data folder.
- **Pillow raised to 12.3 or newer**, clearing five advisories flagged by `pip-audit`.
  M110 decodes untrusted images with Pillow; those specific issues were in code paths
  M110 doesn't use, but the old floor allowed years-old builds.
- **Image decompression bombs are capped.** Rendering now refuses absurdly large images
  (over 300 megapixels — far beyond any real frame or mosaic) instead of trying to
  allocate them.

## [0.2.0-beta.1] - 2026-07-15

### Added
- **Plan a night.** On the Planning page, pick a night, choose how many **targets**
  (default 4), and M110 builds a real observing **schedule** — back-to-back,
  non-overlapping slots on 10-minute boundaries, each with a start time, duration,
  altitude at start, filter, and moon impact. The highest-priority target that's up at
  astronomical dark goes first; each next target starts when the previous one ends;
  targets about to leave the season go before ones that will keep. Durations adapt:
  a target that reaches *deep stack* sooner gets a shorter slot, and the schedule
  keeps filling until dawn rather than stranding dark hours. Reorder or drop slots
  (the schedule re-chains instantly), then **save a field guide** — a clean, printable
  plan you can browse and view right in the app.
- **Altitude timeline.** The plan is drawn as an altitude-vs-time chart: each target's
  curve across the dark window, the **moon's track** while it's up, your device's
  **start ceiling**, and the scheduled slots as colored time bands.
- **The schedule respects your telescope.** Smart scopes like the Seestar refuse to
  *start* a capture too close to the zenith (~78° for the S50) — proposed start times
  now stay safely below that ceiling, catching high targets on their rising or setting
  side instead. Dwarf devices get a softer quality guideline. Short "last-chance"
  slots on a setting target are flagged **⚠** so you can keep or drop them knowingly.
- **Smarter ranking.** Catalog completion oddities that aren't imaging targets (M40 —
  a double star; M73 — an asterism) no longer claim dark-sky time, and very faint,
  diffuse targets are down-weighted by surface brightness — a showpiece outranks a
  stretch target on a small scope.

### Fixed
- **Moon information is now trustworthy.** The plan header describes the whole night
  ("29% lit · up at dusk (+6°) · sets 23:05"), not one misleading snapshot; the
  per-target **Moon** column only shows a separation while the moon is actually up
  ("—" once it sets) and grades its impact by phase, proximity, and your filter
  (narrowband is largely immune). Also fixed a bug that could print a moon separation
  roughly double the real value.
- **Plans can no longer be saved under the wrong date.** Changing the night or the
  location clears the stale plan (regenerate for the new night); a saved field guide
  is always stamped with the night its astronomy was computed for.
- **The date picker works.** The calendar popup showed "…" instead of most day
  numbers and greyed out the selected date; day numbers, weekday names, and the
  selection now render properly in both light and dark themes — and the "Night:"
  field itself is no longer near-unreadable in dark mode.

### Changed
- Field guides now note both dates: when the plan was generated and which night it's
  for. Season labels are no longer printed beside a dated recommendation (they read
  as contradictory).

### Removed
- The published website's *Priority Targets* section. It was driven by the old
  hand-edited priorities file, which the automatic ranking replaces.

## [0.1.0-beta.3] - 2026-07-14

### Added
- **Planning page + location profiles.** A new **Planning** pane in the nav rail is
  the home for session planning. It starts with a **location selector**, your
  **priority targets**, and a **Manage site profiles** section where you can create,
  edit, and delete observing-site profiles — coordinates, elevation, timezone, and an
  imported horizon (`.hrz`) skyline — with an optional online **place-name lookup** to
  fill in coordinates. This is the foundation the automatic prioritizer and session
  planner build on next.
- **Automatic priority ranking.** The Planning page now ranks your targets for you —
  by goal membership, how soon the season closes, how much integration they still need
  (type-aware: nebulae need far more than clusters), and how well they sit tonight from
  your site. A **Strategy** toggle (capture-many ↔ go-deep) and **tuning weights** re-rank
  instantly; **Pin/Deprioritize** still compose on top. The heavy sky math runs once a
  day in the background.
- **Light-dome estimate for a site.** In a site profile, **Compute light-dome…**
  estimates your local light-pollution "glow" — how high the sky is washed out toward
  nearby towns in each direction — from a bundled worldwide town dataset and your
  location (optionally calibrated by a Bortle number). Planning uses it to favor
  targets away from your brightest horizons. The result is saved with the profile and
  can be hand-edited.
- The **user guide** is now linked from the app's Help menu and the website.

### Fixed
- **Combined captures count for both objects.** A two-object capture folder (like
  `M81 M82`) now credits its integration to *both* catalog objects, and no longer
  creates a phantom "M81 M82" object in your Library (existing libraries are cleaned
  up automatically on first launch — the library format steps to v4). The Processing
  queue's first column is now honestly labelled **Target**: a combined capture and a
  solo capture of the same object are separate stacks to process, not duplicates.
- **Import preview checkboxes render on every row** on macOS (clicks toggled them
  correctly, but only the current row's checkbox was visible).

## [0.1.0-beta.2] - 2026-07-12

### Added
- **Update notifications.** M110 checks GitHub for a newer release on launch (about
  once a day) and shows a quiet, dismissible banner when one is available, with
  **Download** and **Skip this version**. Check anytime via **Help → Check for
  updates…**, or turn the launch check off in **Preferences → Updates**. The check
  degrades silently when you're offline and sends no data.
- **Holding area: assign many files at once.** Select multiple rows in the holding
  area and assign them all to the same object and kind in one step, instead of one row
  at a time.

### Fixed
- **Import now scans every subfolder, consistently.** Some capture folders nested more
  than one level deep could be missed depending on how you started the import. The
  importer now walks the whole folder tree the same way from every entry point, and shows
  a clear summary after scanning — how many objects and files it found, and how many files
  it couldn't identify (which go to the holding area for you to assign). A detailed scan
  log is also written to help diagnose future import surprises.
- **Holding area: assign files to any object name.** The Object field accepts any
  name you type — including an object not yet in your library (a new entry is created
  when you assign) — but it looked like a fixed drop-down. It now clearly reads as
  type-or-pick, with a placeholder and search-as-you-type.
- **Window can be resized narrower.** A few long description lines didn't wrap, which
  forced the main window to a wide minimum it wouldn't shrink below (most noticeable on
  the empty-library Overview). Those lines now wrap, so the window resizes down normally.

## [0.1.0-beta.1] - 2026-07-10

First public beta.

### Added
- **DwarfLab Dwarf 3 support.** Import recognizes the Dwarf 3's on-device layout —
  raw subs, in-app stacks, and startrails (routed to Media) — and derives sessions
  from the FITS headers, so capture tracking works the same as it does for a Seestar.
- **Overview page.** A single dashboard of collapsible sections — goal progress,
  priority targets, integration time & recent sessions, category progress, and goal
  management — each remembering whether you left it open or closed.
- **Media, in the Library.** A Deep sky / Media toggle switches the Library between
  your catalog objects and your lunar / planetary / scenery / startrails media.
- **Feed view.** A reverse-chronological, photo-blog-style view of your objects, as a
  third Library view alongside List and Grid.
- **Processing: "Ready to import"** — objects with finished Siril output waiting to be
  pulled in are grouped at the top of the Processing queue.
- **Backups** — hardlinked, dated snapshots of your library to an external
  destination, with retention and one-click restore.
- **Publishing** — export a selective static website of your collection to a folder.
- Continuous integration runs the test suite on every push and pull request
  (Python 3.11 + 3.14); contributor docs (`CONTRIBUTING.md`, Code of Conduct, security
  policy, issue/PR templates).
- Import: **live scan progress** shows the current folder and a running file count, so
  a slow scan over a network share clearly shows progress.

### Changed
- **Simpler navigation** — the nav rail is now four pages: **Library · Overview ·
  Import · Processing**. The Library is home and opens as a thumbnail grid.
- The holding area splits a mixed import folder into one row **per detected object**,
  so each can be assigned independently.

### Fixed
- **First launch no longer shows "Sync failed"** on a brand-new (empty) library.
- **Processing accuracy** — objects whose finished stack lives among their working
  files now show the correct "In stack" frame count and a correct "+ new" backlog
  (previously blank / inflated). The Overview integration table no longer shows blank
  cells for some objects.
- No longer crashes on **Windows** first launch (engine text files are read/written as
  UTF-8, not the OS locale encoding).
- Import: **Cancel** now interrupts a scan mid-folder; no longer crashes on Linux when
  a background sync finishes while the window is hidden.
- Table sizing throughout Overview / Processing / object detail no longer truncates a
  row or leaves dead space.

### Removed
- The separate **Summary, Goals, Sessions, Journal,** and **Media** nav pages — all
  folded into the Library and Overview (see *Changed*).

---

<!--
Release entries look like:

## [0.1.0-beta.1] - 2026-07-XX
### Added / Changed / Fixed / Removed
- ...

Keep the newest release at the top, under [Unreleased]. Move Unreleased items
into a dated, versioned section when you cut a release.
-->
