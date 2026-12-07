#!/usr/bin/env python3
"""Safely swap the source PDF for an existing arrangement, preserving its UID.

Identical text is required by default. A separately reviewed, reasoned override
can replace a revised chart; the audit records both fingerprints and the reason.
A timestamped replacement record retires the previous PDF from future books.

Usage:
    python scripts/replace_song.py --uid S00023 --pdf 'New Chart.pdf' --check
    python scripts/replace_song.py --uid S00023 --pdf 'New Chart.pdf' --apply
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import tempfile
import unicodedata
from pathlib import Path

import pymupdf

from song_catalogue import (CATALOGUE, OUTPUT, SHEETS, UID_PATTERN,
                            checked_pdf_path, encode_catalogue, load_catalogue)
from song_replacements import (REPLACEMENTS, load_replacements, encode_replacements)


def fingerprint(path):
    with pymupdf.open(path) as source:
        if not source.is_pdf or source.needs_pass or source.page_count < 1:
            raise ValueError(f'Unreadable/empty PDF: {path.name}')
        normalized = ''.join(unicodedata.normalize(
            'NFKC', ' '.join(page.get_text('text') for page in source)).casefold().split())
        if len(normalized) < 80:
            raise ValueError(f'Cannot establish a reliable text match: {path.name}')
        return hashlib.sha256(normalized.encode('utf-8')).hexdigest(), source.page_count


def prepare(uid, filename, *, reviewed_different=False, reason='', title=None, artist=None):
    if not UID_PATTERN.fullmatch(uid):
        raise ValueError('Use a permanent UID such as S00023, not a display ID')
    before, fields, rows = load_catalogue()
    existing = [r for r in rows if r['song_uid'] == uid]
    if len(existing) != 1:
        raise ValueError(f'Expected exactly one catalogue record for {uid}, found {len(existing)}')
    row = existing[0]
    if row['status'].strip().lower() != 'include':
        raise ValueError(f'{uid} is not currently included')
    old_name = row['source_pdf'].strip()
    if not old_name or filename == old_name:
        raise ValueError('Replacement PDF must differ from existing source')
    old_path = checked_pdf_path(old_name)
    new_path = checked_pdf_path(filename)
    if any(r['source_pdf'].strip() == filename for r in rows):
        raise ValueError(f'Replacement source is already registered: {filename}')
    replaced_before, replacements = load_replacements()
    known_retired = {r['old_source_pdf'] for r in replacements}
    if filename in known_retired or old_name in known_retired:
        raise ValueError('Source is already retired; avoid conflicting replacement histories')
    if any(r['new_source_pdf'] == filename for r in replacements):
        raise ValueError('Replacement PDF already appears in replacement history')
    old_fp, old_count = fingerprint(old_path)
    new_fp, new_count = fingerprint(new_path)
    match = old_fp == new_fp
    if not match and not reviewed_different:
        raise ValueError('PDF text differs: use --reviewed-different with a documented --reason')
    if not match and (len(reason.strip()) < 12 or '\n' in reason or '\r' in reason):
        raise ValueError('A reviewed-different replacement requires a one-line reason (at least 12 characters)')
    if title is not None and (not title.strip() or '\n' in title or '\r' in title):
        raise ValueError('Replacement title must be a nonempty single line')
    if artist is not None and ('\n' in artist or '\r' in artist):
        raise ValueError('Replacement artist must be a single line')
    original = dict(row)
    row['source_pdf'] = filename
    if title is not None:
        row['title'] = title.strip()
        if 'toc_entry' in fields:
            row['toc_entry'] = title.strip()
    if artist is not None and 'artist' in fields:
        row['artist'] = artist.strip()
    review = {'content_equal': match, 'old_text_sha256': old_fp,
              'new_text_sha256': new_fp,
              'reviewed_different': bool(reviewed_different and not match),
              'reason': reason.strip() if not match else ''}
    return (before, fields, rows, original, replaced_before, replacements,
            old_count, new_count, review)


def stage_bytes(path, payload, prefix):
    with tempfile.NamedTemporaryFile('wb', prefix=prefix, suffix='.tmp',
                                     dir=path.parent, delete=False) as output:
        dest = Path(output.name)
        output.write(payload)
        output.flush()
        os.fsync(output.fileno())
        return dest


def apply(prepared):
    before, fields, rows, original, prev_reg, replacements, old_count, new_count, review = prepared
    date = dt.datetime.now().astimezone()
    stamp = date.strftime('%Y%m%d_%H%M%S_%f')
    updated = encode_catalogue(before, fields, rows)
    if updated == before:
        raise ValueError('Nothing to replace')
    updated_row = next(row for row in rows if row['song_uid'] == original['song_uid'])
    event = {'date': date.date().isoformat(), 'song_uid': original['song_uid'],
             'title': updated_row['title'], 'key': original['key'],
             'old_source_pdf': original['source_pdf'], 'new_source_pdf': updated_row['source_pdf']}
    next_registry = encode_replacements(prev_reg, replacements + [event])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    backups = OUTPUT / 'backups'
    backups.mkdir(parents=True, exist_ok=True)
    old_csv_backup = backups / f'songs_before_replace_song_{stamp}.csv'
    old_reg_backup = backups / f'song_replacements_before_replace_song_{stamp}.csv'
    audit_path = OUTPUT / f'replace_song_{stamp}.json'
    audit = {'action': 'replace_song', 'timestamp': date.isoformat(timespec='seconds'),
             'change': event, 'content_review': review, 'old_source_pdf_pages': old_count,
             'new_source_pdf_pages': new_count, 'catalogue_records_after': len(rows),
             'catalogue_backup': str(old_csv_backup),
             'replacement_register_backup': str(old_reg_backup) if prev_reg else None,
             'before_sha256': hashlib.sha256(before).hexdigest(),
             'after_sha256': hashlib.sha256(updated).hexdigest(),
             'source_pdfs_modified': False, 'source_pdfs_deleted': False}
    temps = []
    wrote_catalogue = wrote_registry = False
    try:
        with old_csv_backup.open('xb') as stream:
            stream.write(before)
            stream.flush()
            os.fsync(stream.fileno())
        if prev_reg:
            with old_reg_backup.open('xb') as stream:
                stream.write(prev_reg)
                stream.flush()
                os.fsync(stream.fileno())
        csv_tmp = stage_bytes(CATALOGUE, updated, '.replace_catalogue_')
        reg_tmp = stage_bytes(REPLACEMENTS, next_registry, '.replace_registry_')
        audit_tmp = stage_bytes(audit_path, (json.dumps(audit, indent=2, ensure_ascii=False) + '\n').encode('utf-8'), '.replace_audit_')
        temps.extend([csv_tmp, reg_tmp, audit_tmp])
        if CATALOGUE.read_bytes() != before or load_replacements()[0] != prev_reg:
            raise RuntimeError('Catalogue or replacement history changed during operation')
        os.replace(csv_tmp, CATALOGUE)
        wrote_catalogue = True
        temps.remove(csv_tmp)
        try:
            os.replace(reg_tmp, REPLACEMENTS)
            wrote_registry = True
            temps.remove(reg_tmp)
        except Exception:
            rollback = stage_bytes(CATALOGUE, before, '.replace_rollback_')
            try:
                os.replace(rollback, CATALOGUE)
            finally:
                if rollback.exists():
                    rollback.unlink()
            raise
        os.replace(audit_tmp, audit_path)
        temps.remove(audit_tmp)
    finally:
        for tmp in temps:
            if tmp.exists():
                tmp.unlink()
    return old_csv_backup, audit_path, event


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--uid', required=True, help='Permanent song UID')
    parser.add_argument('--pdf', required=True, help='Exact replacement PDF basename')
    parser.add_argument('--reviewed-different', action='store_true',
                        help='Allow changed musical text only with an explicit review reason')
    parser.add_argument('--reason', default='', help='Why this changed chart was reviewed and accepted')
    parser.add_argument('--title', help='Revised title for the same permanent song UID')
    parser.add_argument('--artist', help='Revised artist attribution')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        prepared = prepare(args.uid.strip(), args.pdf,
                           reviewed_different=args.reviewed_different,
                           reason=args.reason, title=args.title, artist=args.artist)
    except Exception as exc:
        parser.error(f'Validation failed; no changes made: {exc}')
    old_row = prepared[3]
    print('REPLACE SONG - ' + ('CHECK ONLY' if args.check else 'APPLY'))
    print(f"UID: {old_row['song_uid']} | {old_row['title']} | key {old_row['key']}")
    print(f"Old source (retained locally): {old_row['source_pdf']} ({prepared[6]} pages)")
    print(f'New source: {args.pdf} ({prepared[7]} pages)')
    print(f"Historical addition date: {old_row.get('added_date') or '(not recorded)'}")
    print('Replacement date: date of --apply; displayed on the replacement chart.')
    if prepared[8]['content_equal']:
        print('Verified identical extractable chart text.')
    else:
        print('REVIEWED DIFFERENT CHART: extractable text differs.')
        print('Review reason:', prepared[8]['reason'])
    print('Permanent UID, key and position preserved; original addition date retained for provenance.')
    if args.title is not None:
        print('Revised catalogue title:', args.title)
    if args.check:
        print('PREVIEW ONLY: no files changed.')
        return
    try:
        backup, audit_path, event = apply(prepared)
    except Exception as exc:
        parser.error(f'Apply failed: {exc}')
    print(f"APPLIED: replacement dated {event['date']}.")
    print('Catalogue backup:', backup)
    print('JSON audit:', audit_path)
    print('Retired source remains local and will not reappear as Unreviewed.')


if __name__ == '__main__':
    main()
