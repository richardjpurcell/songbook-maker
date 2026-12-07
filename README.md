# Songbook Maker

Builds a private, navigable PDF songbook from locally stored song sheets. The generated book contains a title page, a concise usage guide, a key-based table of contents, printable chart pages, a clickable alphabetical appendix, and a dated Change Log. Each chart page links back to **both** indexes, and separate arrangements of the same song remain separate entries. Titles are alphabetically sorted within each musical key and in the alphabetical appendix, ignoring leading **A**, **An**, or **The** while preserving the displayed title.

## Set up and build

```bash
cd ~/Projects/songbook_maker
conda activate songbook-maker
python scripts/build_songbook.py
open output/songbook.pdf
```

The builder reads `data/metadata/songs.csv`, loads chart PDFs from `data/song_sheets/`, and writes `output/songbook.pdf` and `output/build_report.txt`. It never modifies source song PDFs or the catalogue. PDF bookmarks, chart-page scaling safeguards, blank-page auditing, and both sets of index links are retained. The builder also includes a **180° presentation-only orientation correction** for a known legacy chart; the original source PDF is untouched.

### Key-section ordering

The key-based Table of Contents and the corresponding chart sections follow **alphabetical musical-key order**, with major keys preceding their minor forms when their names share a letter (for example, `A`, `Am`, `B`, `Bm`). Only keys present in the catalogue are displayed. `Unknown` follows the named keys, and an optional `Unreviewed PDFs` section follows `Unknown`. Key ordering does **not** depend on the order of rows in `songs.csv`.

Within each key, **chart presentation order is alphabetical by title**, ignoring leading articles and insignificant accents; it is not the order of historical catalogue positions or permanent UIDs. The historical `position` values still determine the printed chart display labels (such as `E001`, `E002`), so existing chart-page identifiers remain stable even when titles move in the contents. The key-based contents show titles **without these labels**, while the chart headers retain them. Permanent `song_uid` values do not change. Contents links, appendix links, return links, and PDF bookmarks are rebuilt against actual page locations.

## Add an arrangement

Copy the source PDF into `data/song_sheets/`, preferably using this naming convention:

`Song_Title_Optional_Version_Key.pdf`

For example: `Example_Song_Live_G.pdf`. This is a helpful naming convention, **not** an inference rule: the catalogue controls title, key, permanent UID, and inclusion status. Spaces and apostrophes are allowed in source filenames.

Preview first (use quotes around filenames and titles that contain spaces or apostrophes):

```bash
python scripts/add_song.py --pdf "New_Song_G.pdf" --title "New Song" --key G --check
```

If the preview is correct, explicitly apply the change and rebuild:

```bash
python scripts/add_song.py --pdf "New_Song_G.pdf" --title "New Song" --key G --apply
python scripts/build_songbook.py
open output/songbook.pdf
```

Optional: `--artist "Artist Name"`. Supported key notation includes `G`, `Am`, `Bb`, `F#m`, and the deliberate value `Unknown` when musical evidence is insufficient. The utility checks that the source exists, is a readable nonempty PDF, and is not already registered under any status. It validates existing permanent UIDs and creates the next `S#####` UID. It appends a new `status=include` row without modifying existing records, retaining all existing catalogue columns and choosing the next available position in that key section. Identical titles are allowed for distinct arrangements; the preview warns about them. The legacy `id` field is deliberately left blank because **builder-generated display IDs are not permanent identifiers**.

## Exclude an arrangement without deleting it

Use its **permanent `song_uid`**, not its displayed key/number label:

```bash
python scripts/remove_song.py --uid YOUR_SONG_UID --check
python scripts/remove_song.py --uid YOUR_SONG_UID --apply
python scripts/build_songbook.py
```

Replace `YOUR_SONG_UID` with the actual permanent UID from the catalogue. The preview displays the title, key, current status and original source filename. `--apply` changes **only** that catalogue row's status from `include` to `exclude`; it does **not** delete the row or PDF. Nonexistent IDs, duplicates, already excluded records, and records not currently included are refused. Re-adding a previously excluded song is a separate, deliberate future operation; do not add a second record for its original PDF.

Every successful add/remove operation creates a timestamped original CSV backup under `output/backups/` and a JSON audit under `output/`, including checksums. These files remain local and are ignored by Git. Both operations require an explicit `--check` or `--apply`; no flag means no change.

### Date added and change log

Each included chart displays its catalogue `added_date` at the right of the chart header. The field uses ISO `YYYY-MM-DD` internally and renders as a readable calendar date. New charts receive their actual local addition date when `add_song.py --apply` runs. Older collections may adopt an explicitly documented legacy baseline date; such a baseline is an assigned catalogue date, **not** evidence of an individually recorded addition event.

A **Change Log** follows the alphabetical index. It lists documented `added`, `removed`, and `version_removed` events from `data/metadata/song_history.csv` and `replaced` events from `data/metadata/song_replacements.csv`. Legacy baseline dates do not appear as addition actions. The guarded add/remove/replace operations create timestamped local backups and audits while preserving source PDFs. Removing an arrangement excludes the entire chart from the book; removing a chart version can instead retain selected pages of the same source PDF and permanent song UID.

A project-specific, guarded one-time migration (`scripts/initialize_song_dates.py`) is provided for the verified pre-history catalogue checkpoint. Review its documented constraints before using it; it refuses unexpected catalogue versions and repeated initialization. The general builder does not require that migration on newly created catalogues.

The builder never puts a PDF associated with **any** `status=exclude` record into the **Unreviewed PDFs** section. A legacy duplicate also has a dedicated regression guard, and excluded source PDFs remain in local storage. A source with an active `include` record remains included even if a separate historical row also references and excludes that filename. Uncatalogued and review-held sources may still appear in Unreviewed PDFs; they are clearly identified, without inferring a musical key.

### Select pages from a multi-version source chart

For an existing chart PDF with multiple arrangements on separate pages, the optional `data/metadata/song_page_selections.csv` records an explicit choice of source pages by **permanent `song_uid`**, exact source filename, and **1-based** source page numbers. The builder validates these selections and includes only the selected pages in the generated book, without deleting or editing any page of the source PDF. A documented retirement of an unused version can be recorded as `version_removed` in `song_history.csv` and shown as **Version removed** in the Change Log. This differs from `remove_song.py`, which excludes the entire catalogue entry.

Source-page selections are deliberate reviewed metadata changes; use a guarded workflow and preview/test the resulting PDF rather than treating the selections file as an automatic duplicate detector. The December batch utility, `scripts/step79_process_changes.py`, is tied to a specific catalogue checkpoint and six verified incoming PDFs; **it is not a general-purpose import command and should not be rerun** after a successful application.

The existing `scripts/sync_catalogue.py` remains available for broad folder inventory/synchronization. For intentional individual additions, prefer `add_song.py`: it verifies the supplied key and makes the operation explicit.

## Publication title, version and date

Edit `config/songbook.json` to customize the cover title or start a new major version (the title shown here is only an example):

```json
{
  "title": "My Songbook",
  "major_version": 1
}
```

On a first build, the cover shows **Version 1.0** and the local machine's **Last updated** date. The builder records publication metadata in `output/publication_state.json`, which is deliberately **local and not tracked**. Each subsequent successful build compares a SHA-256 fingerprint of the catalogue, the dated change-history and replacement registers, optional source-page selections, the actual included chart PDFs (including any unreviewed charts), the builder script and the optional configuration. If they have not changed, the version and date stay the same. If they change, the minor edition advances (`1.0`, `1.1`, `1.2`, ...), and the date becomes the local date of that successful build. Manually increasing `major_version` starts at `.0` again.

For a deliberately grouped, already reviewed set of changes that belongs to an
existing publication edition, the builder supports an explicit version lock:

```bash
python scripts/build_songbook.py --keep-version 1.5
```

Replace `1.5` with the **actual version in `output/publication_state.json`**.
The command refuses a missing or different saved version. On success it updates
the publication fingerprint and last-update date while retaining the existing
major/minor version. Subsequent unchanged builds remain stable; a later changed
build without this option increments normally. This option does **not** bypass
catalogue backups or change-log recording, which are handled by the separate
add/remove/replace utilities. Use it only after inspecting the catalogue changes.

**Keep `output/publication_state.json` in your local backups** along with the catalogue and songbook. If that local file is lost or `output/` is cleared, the next build starts a fresh `1.0` publication sequence; it cannot infer a previous sequential edition from Git or the PDF. Backups/audits and generated PDFs are also local-only.

The two new front-matter pages are included in the PDF page count. The guide page includes a **clickable GitHub repository link** to https://github.com/richardjpurcell/songbook-maker for the source code and documentation. This link does not publish or embed any private chart PDFs. All contents and alphabetical destinations, chart return links and bookmarks are calculated from actual assembled page positions rather than assuming the contents begin at PDF page 1.

## Test without private song PDFs

These commands create synthetic source PDFs in temporary directories and/or exercise pure scaling logic. They never open or modify the private source song sheets:

```bash
python scripts/test_scaling.py
python scripts/test_source_rotation.py
python scripts/test_alphabetical_index.py
python scripts/test_key_order.py
python scripts/test_duplicate_exclusion.py
python scripts/test_new_pdf.py
python scripts/test_catalogue_utilities.py
python scripts/test_front_matter.py
python scripts/test_catalogue_compatibility.py
python scripts/test_date_migration.py
python scripts/test_same_edition_removals.py
python scripts/test_replacements.py
python scripts/test_step79_update.py
```

The catalogue compatibility test reads the local catalogue **metadata** but generates replacement synthetic chart PDFs in a temporary directory; it never copies your original source PDFs. `output/build_report.txt` shows curated and unreviewed chart counts, front matter, contents and alphabetical page counts, Change Log event counts, link counts, skipped blank pages, conservative enlargements, and source-page rotations.

## Privacy and GitHub

The repository ignores `data/song_sheets/*`, `data/table_of_contents/*` and `output/*` (except each `.gitkeep`). **Never commit source PDFs, generated songbooks, private backups, or private audit data.** Only stage code, configuration, documentation and deliberately reviewed catalogue metadata. Verify before any commit:

```bash
git status --short
git ls-files '*.pdf'    # Must print nothing
git diff --cached --name-only
```

If `git ls-files '*.pdf'` prints any filenames, stop and investigate before committing or pushing.

## Replace an existing arrangement with an updated source PDF

For a revised chart that replaces an existing arrangement, retain its permanent
`song_uid`, key, catalogue position and original `added_date` in the catalogue
for historical provenance. The **chart header displays the date of its most
recent replacement** as `Replaced Mon DD, YYYY`, drawn from the dated replacement
register. Charts never replaced continue to display `Added Mon DD, YYYY`.
Put the replacement
PDF in `data/song_sheets/` and preview before applying:

```bash
python scripts/replace_song.py --uid S00001 --pdf "Replacement_Chart_G.pdf" --check
python scripts/replace_song.py --uid S00001 --pdf "Replacement_Chart_G.pdf" --apply
```

By default, replacements require **identical normalized extractable chart text**
(to guard against replacing the wrong arrangement). If the new chart's text
differs, a deliberate reviewed replacement is possible using
`--reviewed-different` and an explicit one-line `--reason` of at least 12
characters. For example:

```bash
python scripts/replace_song.py --uid S00001 --pdf "Revised_Chart_G.pdf" \
  --reviewed-different --reason "Reviewed and approved revised performance chart" --check
python scripts/replace_song.py --uid S00001 --pdf "Revised_Chart_G.pdf" \
  --reviewed-different --reason "Reviewed and approved revised performance chart" --apply
```

Optional `--title` and `--artist` parameters can update attribution for the
same arrangement while preserving its permanent UID, key, historical position,
and original addition date. These options require deliberate review: different
extracted text does **not** itself establish that two charts are the same song.

`--apply` updates the catalogue source filename and writes
backups, an audit, and a dated record to `data/metadata/song_replacements.csv`.
Both PDFs remain local and unchanged. The retired filename is excluded from
Unreviewed PDFs and future catalogue synchronization. The PDF **Change Log**
shows a `Replaced` event with its action date. The original song's `added_date`
remains available as historical metadata, but is not used as the displayed date
of a replacement chart.

The replacement register, `song_history.csv`, and optional
`song_page_selections.csv` are **metadata**, not PDFs; they should be committed
along with catalogue changes after inspection. Never commit
source sheets, generated books, or JSON audits.
