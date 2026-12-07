#!/usr/bin/env python3
"""Guarded December batch: 4 additions, 2 reviewed replacements, 1 chart-page retirement.

No private PDF is ever deleted or overwritten. Preview is fully read-only.
Stop and inspect a failure; never rerun an interrupted --apply batch blindly.
"""
import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import os
import shutil
import tempfile
from pathlib import Path

import pymupdf

from song_catalogue import (CATALOGUE, HISTORY, OUTPUT, SHEETS, encode_history,
                            load_catalogue, load_history, write_change)
from song_replacements import load_replacements
from add_song import prepare as prepare_add
from replace_song import prepare as prepare_replace, apply as apply_replace

STAGING = SHEETS / 'add_07_12_26'
SELECTIONS = CATALOGUE.parent / 'song_page_selections.csv'
EXPECTED = {
    'Midnight_Special_G.pdf': '9d7ac9ab06c4d93d54b78e8b70f2ec40aa84a65043afa79641b9af7cd5a344ba',
    'The Werewolf - Michael Hurley - D.pdf': '9d61c3f122b29da30a4d75c5849deca4fdafb5459e378ecc12ad58607e2acda6',
    'The Slurf Song  - Michael Hurley - D-3.pdf': '6473ddf3b6cd745326243ad06e43dbbf7dcd1ac55dd46d676f4e37bce891f981',
    'The Hog of the Forsaken - Michael Hurley - D.pdf': '53075d4918a2125f0c9ad0a217d28230645965013f94fa36f2ec351c8fd74715',
    'Clay Pigeons - G - Blaze Foley.pdf': '894ca8b31798ae91ec470b2a4316b37f0b114d768334ffaf93867c5316ae0ccb',
    'Return of the Grievous Angel - A - Gram Parsons.pdf': '02c5a1fc5fe49600e463435f09609efce2d9880a65b993b84b6d50b74db0426e',
}
ADDS = [
    ('Midnight_Special_G.pdf', 'Midnight Special', 'G', 'Traditional'),
    ('The Werewolf - Michael Hurley - D.pdf', 'The Werewolf (Michael Hurley)', 'D', 'Michael Hurley'),
    ('The Slurf Song  - Michael Hurley - D-3.pdf', 'The Slurf Song (Michael Hurley)', 'D', 'Michael Hurley'),
    ('The Hog of the Forsaken - Michael Hurley - D.pdf', 'The Hog of the Forsaken (Michael Hurley)', 'D', 'Michael Hurley'),
]
REPLACE = [
    ('S00004', 'Clay Pigeons.pdf', 'Clay Pigeons - G - Blaze Foley.pdf',
     'Clay Pigeons (Blaze Foley)', 'Blaze Foley',
     'User-reviewed Blaze Foley chart supersedes the earlier John Prine-labelled chart'),
    ('S00161', 'Return of the Grievous Angel-c.pdf',
     'Return of the Grievous Angel - A - Gram Parsons.pdf',
     'Return of the Grievous Angel (Gram Parsons)', 'Gram Parsons',
     'User-reviewed new Gram Parsons arrangement supersedes the earlier chart'),
]
SPANISH_UID = 'S00044'
SPANISH_SOURCE = 'Spanish Pipedream2.pdf'
SELECTION_FIELDS = ['song_uid', 'source_pdf', 'source_pages']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def preflight():
    if not STAGING.is_dir() or STAGING.is_symlink():
        raise ValueError(f'Missing regular staging folder: {STAGING}')
    original, fields, rows = load_catalogue()
    included = sum(r['status'].strip() == 'include' for r in rows)
    if len(rows) != 326 or included != 218:
        raise ValueError(f'Expected pre-batch 326 rows / 218 included; found {len(rows)} / {included}. No changes made.')
    by_uid = {r['song_uid']: r for r in rows}
    for uid, old, new, title, artist, reason in REPLACE:
        row = by_uid.get(uid)
        if not row or row['status'] != 'include' or row['source_pdf'] != old:
            raise ValueError(f'Wrong existing arrangement for {uid}; expected {old!r}')
        if row['key'] != ('G' if uid == 'S00004' else 'A'):
            raise ValueError(f'Unexpected replacement key for {uid}')
        if not (SHEETS / old).is_file():
            raise ValueError(f'Old source missing: {old}')
    spanish = by_uid.get(SPANISH_UID)
    if not spanish or spanish['status'] != 'include' or spanish['source_pdf'] != SPANISH_SOURCE or spanish['key'] != 'G':
        raise ValueError('Spanish Pipedream S00044 differs from the reviewed catalogue row')
    with pymupdf.open(SHEETS / SPANISH_SOURCE) as pdf:
        if pdf.page_count != 3 or 'Spanish Pipedream' not in pdf[0].get_text() or 'Spanish Pipedream' not in pdf[2].get_text():
            raise ValueError('Spanish Pipedream source no longer has the expected two chart versions on pages 1 and 3')
    if SELECTIONS.exists():
        raise ValueError('Page selections already exist; inspect prior batch before rerunning')
    if any(r['action'] == 'version_removed' and r['song_uid'] == SPANISH_UID for r in load_history()[1]):
        raise ValueError('Spanish Pipedream version removal is already in the history')
    retired = {r['old_source_pdf'] for r in load_replacements()[1]}
    for name, expected_digest in EXPECTED.items():
        p = STAGING / name
        if not p.is_file() or p.is_symlink() or p.resolve().parent != STAGING.resolve():
            raise ValueError(f'Expected staged PDF not found: {name!r}')
        if sha(p) != expected_digest:
            raise ValueError(f'Staged PDF differs from the reviewed upload: {name!r}')
        if (SHEETS / name).exists():
            raise ValueError(f'New file already exists in main song folder: {name!r}; possible partial batch')
        if name in retired or any(r['source_pdf'] == name for r in rows):
            raise ValueError(f'New file already registered or retired: {name!r}')
        with pymupdf.open(p) as pdf:
            if not pdf.is_pdf or pdf.needs_pass or len(pdf) != 1:
                raise ValueError(f'Staged PDF must be readable, single-page, unencrypted: {name!r}')
    print('VERIFIED: 326 catalogue records, 218 included; all six PDF hashes match the uploaded project.')
    print('VERIFIED: Spanish Pipedream is one UID S00044 with two versions (pages 1 and 3).')
    print('VERIFIED: pre-existing source PDFs and permanent IDs will not be altered.')
    for name,title,key,artist in ADDS:
        print(f'  ADD     {key}: {title} <- {name}')
    for uid,old,new,title,artist,reason in REPLACE:
        print(f'  REPLACE {uid}: {old} -> {new} | title: {title}')
    print('  RETIRE  S00044 Spanish Pipedream: omit source page 1; retain source page 3')
    return original


def temp_write(path, payload):
    with tempfile.NamedTemporaryFile('wb', dir=path.parent, prefix='.step79_', delete=False) as file:
        file.write(payload)
        file.flush()
        os.fsync(file.fileno())
        return Path(file.name)


def apply_selection():
    prior_history, history = load_history()
    if SELECTIONS.exists() or any(r['action'] == 'version_removed' and r['song_uid'] == SPANISH_UID for r in history):
        raise ValueError('Version removal already recorded')
    now = dt.datetime.now().astimezone()
    event = {'date': now.date().isoformat(), 'action': 'version_removed',
             'song_uid': SPANISH_UID, 'title': 'Spanish Pipedream (first chart version)', 'key': 'G'}
    selection = io.StringIO(newline='')
    writer = csv.DictWriter(selection, fieldnames=SELECTION_FIELDS, lineterminator='\n')
    writer.writeheader()
    writer.writerow({'song_uid': SPANISH_UID, 'source_pdf': SPANISH_SOURCE, 'source_pages': '3'})
    content = selection.getvalue().encode('utf-8')
    changed_history = encode_history(prior_history, history + [event])
    stamp = now.strftime('%Y%m%d_%H%M%S_%f')
    backups = OUTPUT / 'backups'
    backups.mkdir(exist_ok=True, parents=True)
    hb = backups / f'song_history_before_page_selection_{stamp}.csv'
    hb.write_bytes(prior_history)
    sel_tmp = hist_tmp = None
    try:
        sel_tmp = temp_write(SELECTIONS, content)
        hist_tmp = temp_write(HISTORY, changed_history)
        if HISTORY.read_bytes() != prior_history or SELECTIONS.exists():
            raise RuntimeError('History or page selections changed while preparing update')
        os.replace(sel_tmp, SELECTIONS)
        sel_tmp = None
        try:
            os.replace(hist_tmp, HISTORY)
            hist_tmp = None
        except Exception:
            SELECTIONS.unlink()
            raise
    finally:
        for tmp in [sel_tmp,hist_tmp]:
            if tmp and tmp.exists():
                tmp.unlink()
    audit = {'action': 'version_removed', 'timestamp': now.isoformat(), 'event': event,
             'source_pdf': SPANISH_SOURCE, 'omitted_page_number': 1, 'retained_page_number': 3,
             'source_pdfs_deleted': False, 'source_pdfs_modified': False,
             'history_backup': str(hb)}
    (OUTPUT / f'page_selection_{stamp}.json').write_text(json.dumps(audit,indent=2)+'\n')
    print('  LOGGED: Version removed — Spanish Pipedream (first chart version)')


def apply_batch():
    stamp = dt.datetime.now().astimezone().strftime('%Y%m%d_%H%M%S_%f')
    backup = OUTPUT / 'backups' / f'step79_before_batch_{stamp}'
    backup.mkdir(parents=True, exist_ok=False)
    for path in [CATALOGUE,HISTORY,CATALOGUE.parent/'song_replacements.csv', OUTPUT/'publication_state.json']:
        if path.exists():
            shutil.copy2(path, backup / path.name)
    print(f'BACKUP: {backup}')
    for name in EXPECTED:
        src, dest = STAGING / name, SHEETS / name
        # Exclusive creation ensures never overwriting a chart, including if a batch is interrupted.
        with dest.open('xb') as out, src.open('rb') as inp:
            shutil.copyfileobj(inp, out)
            out.flush(); os.fsync(out.fileno())
        if sha(dest) != EXPECTED[name]:
            raise RuntimeError('Copied PDF checksum differs: ' + name)
        print('  COPIED local source:', name)
    for uid, old, new, title, artist, reason in REPLACE:
        p = prepare_replace(uid, new, reviewed_different=True, reason=reason,
                            title=title, artist=artist)
        _, audit, event = apply_replace(p)
        print(f'  REPLACED: {uid} | {event["date"]} | audit {audit.name}')
    for name, title, key, artist in ADDS:
        before, fields, rows, entry, page_count, duplicates = prepare_add(name, title, key, artist)
        backup_path, audit = write_change('add_song', before, fields, rows,
                                          {'song':entry,'source_pdf_pages':page_count})
        print(f'  ADDED: {entry["song_uid"]} | {title} | {entry["added_date"]}')
    apply_selection()
    print('COMPLETE: four additions, two replacements, one source-page version removal.')
    print('Next: python scripts/build_songbook.py')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check', action='store_true', help='No modifications')
    group.add_argument('--apply', action='store_true', help='Apply after successful preview')
    args = parser.parse_args()
    print('DECEMBER SONGBOOK UPDATE — ' + ('CHECK ONLY' if args.check else 'PREFLIGHT BEFORE APPLY'))
    print('Four additions, two explicitly reviewed replacements, one retired Spanish Pipedream chart version.')
    try:
        preflight()
    except Exception as error:
        parser.error(f'Preflight failed: {error}. No changes made.')
    if args.check:
        print('PASS: read-only preview complete; no files changed.')
        return
    print('APPLYING: backup and individual audited operations begin.')
    try:
        apply_batch()
    except Exception as error:
        parser.error(f'Batch interrupted: {error}. STOP; do not rerun --apply. Inspect backups and completed actions.')


if __name__ == '__main__':
    main()
