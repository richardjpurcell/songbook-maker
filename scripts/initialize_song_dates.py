#!/usr/bin/env python3
"""One-time guarded migration: legacy chart date baseline and two audited additions.

The existing catalogue has 317 records, of which 212 are included. The initial
315 records receive a user-selected baseline date (not an asserted historical
addition timestamp); S00316 and S00317 retain their audited addition date.
Only catalogue metadata and the new history CSV are changed, never song PDFs.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import tempfile
from pathlib import Path

from song_catalogue import (CATALOGUE, HISTORY, OUTPUT, encode_catalogue,
                            encode_history, load_catalogue, load_history)

EXPECTED_SHA256 = '9e7db6c88f078a4c8eafeacc656760fe04135ccd35b654dd4493ab5cfa524a83'
BASELINE_DATE = '2026-11-16'
RECENT_DATE = '2026-11-19'
RECENT_UIDS = ('S00316', 'S00317')


def prepare():
    original, fields, rows = load_catalogue()
    if hashlib.sha256(original).hexdigest() != EXPECTED_SHA256:
        raise ValueError('Catalogue differs from the verified 317-record checkpoint; refusing migration')
    if 'added_date' in fields:
        raise ValueError('added_date already exists; do not repeat this migration')
    if len(rows) != 317:
        raise ValueError(f'Expected 317 records, found {len(rows)}')
    if HISTORY.exists():
        raise ValueError('History already exists; review it before initializing')
    by_uid = {row['song_uid']: row for row in rows}
    if any(uid not in by_uid or by_uid[uid]['status'] != 'include' for uid in RECENT_UIDS):
        raise ValueError('Missing expected November 19 additions')
    fields = [*fields, 'added_date']
    baseline = recent = 0
    for row in rows:
        row['added_date'] = ''
        if row['status'] == 'include':
            if row['song_uid'] in RECENT_UIDS:
                row['added_date'] = RECENT_DATE
                recent += 1
            else:
                row['added_date'] = BASELINE_DATE
                baseline += 1
    if (baseline, recent) != (210, 2):
        raise ValueError(f'Expected 210 baseline and 2 recorded new charts; got {baseline} and {recent}')
    events = []
    for uid in RECENT_UIDS:
        song = by_uid[uid]
        events.append({'date': RECENT_DATE, 'action': 'added', 'song_uid': uid,
                       'title': song['title'], 'key': song['key']})
    updated = encode_catalogue(original, fields, rows)
    history = encode_history(b'', events)
    return original, updated, history, baseline, recent


def atomic_file(path, data):
    with tempfile.NamedTemporaryFile('wb', dir=path.parent,
                                     prefix=f'.{path.stem}_', suffix='.tmp',
                                     delete=False) as handle:
        temp = Path(handle.name)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    return temp


def apply(original, updated, history, baseline, recent):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    backup_dir = OUTPUT / 'backups'
    backup_dir.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now().astimezone()
    stamp = now.strftime('%Y%m%d_%H%M%S_%f')
    backup_path = backup_dir / f'songs_before_date_migration_{stamp}.csv'
    audit_path = OUTPUT / f'initialize_song_dates_{stamp}.json'
    staged_catalogue = staged_history = staged_audit = None
    catalogue_committed = False
    try:
        with backup_path.open('xb') as handle:
            handle.write(original)
            handle.flush()
            os.fsync(handle.fileno())
        staged_catalogue = atomic_file(CATALOGUE, updated)
        staged_history = atomic_file(HISTORY, history)
        payload = {'action': 'initialize_song_dates', 'timestamp': now.isoformat(),
                   'baseline_date': BASELINE_DATE, 'baseline_arrangements': baseline,
                   'audited_addition_date': RECENT_DATE, 'audited_additions': recent,
                   'song_uids': list(RECENT_UIDS), 'catalogue_backup': str(backup_path),
                   'before_sha256': hashlib.sha256(original).hexdigest(),
                   'after_sha256': hashlib.sha256(updated).hexdigest(),
                   'source_pdfs_modified': False, 'source_pdfs_deleted': False}
        staged_audit = atomic_file(audit_path, (json.dumps(payload, indent=2) + '\n').encode())
        if CATALOGUE.read_bytes() != original or HISTORY.exists():
            raise RuntimeError('Catalogue or history changed during migration; refusing')
        try:
            os.replace(staged_catalogue, CATALOGUE)
            staged_catalogue = None
            catalogue_committed = True
            os.replace(staged_history, HISTORY)
            staged_history = None
        except Exception:
            if catalogue_committed:
                rollback = atomic_file(CATALOGUE, original)
                os.replace(rollback, CATALOGUE)
            raise
        os.replace(staged_audit, audit_path)
        staged_audit = None
    finally:
        for tmp in (staged_catalogue, staged_history, staged_audit):
            if tmp is not None and tmp.exists():
                tmp.unlink()
    return backup_path, audit_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true', help='Preview only')
    mode.add_argument('--apply', action='store_true', help='Make guarded, backed-up metadata changes')
    args = parser.parse_args()
    try:
        original, updated, history, baseline, recent = prepare()
    except Exception as exc:
        parser.error(f'No changes made: {exc}')
    print('INITIALIZE SONG DATES — ' + ('PREVIEW ONLY' if args.check else 'APPLY'))
    print(f'{baseline} older included charts -> {BASELINE_DATE} (legacy baseline)')
    print(f'{recent} audited additions -> {RECENT_DATE} (actual recorded additions)')
    print('Change Log will contain 2 added entries; baseline entries are not action events.')
    print('Review/excluded records retain blank addition dates; source PDFs are untouched.')
    if args.check:
        print('No files changed.')
        return
    backup, audit = apply(original, updated, history, baseline, recent)
    print('Migration applied. Catalogue backup:', backup)
    print('Migration audit:', audit)
    print('History:', HISTORY)
    print('Next: python scripts/build_songbook.py')


if __name__ == '__main__':
    main()
