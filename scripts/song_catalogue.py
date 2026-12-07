"""Guarded CSV catalogue operations shared by add_song and remove_song.

Catalogue files alone are modified. Source PDFs are never opened for writing.
Backups and audits are written beneath output/ (ignored by Git).
"""
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = ROOT / 'data' / 'metadata' / 'songs.csv'
SHEETS = ROOT / 'data' / 'song_sheets'
OUTPUT = ROOT / 'output'
HISTORY = ROOT / 'data' / 'metadata' / 'song_history.csv'
HISTORY_FIELDS = ['date', 'action', 'song_uid', 'title', 'key']
REQUIRED = {'song_uid', 'title', 'key', 'status', 'source_pdf', 'position'}
UID_PATTERN = re.compile(r'S\d{5,}\Z')
KEY_PATTERN = re.compile(r'[A-G](?:#|b)?m?\Z')


def load_catalogue():
    if not CATALOGUE.is_file() or CATALOGUE.is_symlink():
        raise ValueError(f'Expected a regular catalogue CSV: {CATALOGUE}')
    original = CATALOGUE.read_bytes()
    try:
        with io.StringIO(original.decode('utf-8-sig'), newline='') as stream:
            reader = csv.DictReader(stream)
            fields = reader.fieldnames or []
            if not fields or len(fields) != len(set(fields)):
                raise ValueError('Missing or duplicated catalogue column names')
            if not REQUIRED.issubset(fields):
                raise ValueError(f'Missing catalogue columns: {sorted(REQUIRED - set(fields))}')
            rows = list(reader)
    except UnicodeError as exc:
        raise ValueError('Catalogue must be UTF-8 CSV') from exc
    if not rows:
        raise ValueError('Catalogue contains no records')
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise ValueError('Malformed catalogue row: missing or extra CSV fields')
    uids = [(r['song_uid'] or '').strip() for r in rows]
    if any(not UID_PATTERN.fullmatch(u) for u in uids):
        raise ValueError('Every existing song_uid must match S plus at least five digits')
    if len(uids) != len(set(uids)):
        raise ValueError('Duplicate permanent song_uid in the catalogue')
    return original, fields, rows


def encode_catalogue(original, fields, rows):
    newline = '\r\n' if b'\r\n' in original else '\n'
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator=newline, extrasaction='raise')
    writer.writeheader()
    writer.writerows(rows)
    prefix = b'\xef\xbb\xbf' if original.startswith(b'\xef\xbb\xbf') else b''
    result = prefix + output.getvalue().encode('utf-8')
    with io.StringIO(result.decode('utf-8-sig'), newline='') as verify:
        assert list(csv.DictReader(verify)) == rows
    return result


def checked_pdf_path(filename):
    if (not filename or Path(filename).name != filename or '/' in filename or
            '\\' in filename or filename in ('.', '..') or Path(filename).suffix.lower() != '.pdf'):
        raise ValueError('Source PDF must be a single .pdf filename, not a path')
    path = SHEETS / filename
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Source PDF not found as a regular local file: {filename}')
    if path.resolve().parent != SHEETS.resolve():
        raise ValueError('Source PDF must remain inside data/song_sheets')
    return path


def load_history():
    """Read the reviewed, append-only public catalogue event log (if present)."""
    if HISTORY.is_symlink():
        raise ValueError('Song history must not be a symlink')
    if not HISTORY.exists():
        return b'', []
    original = HISTORY.read_bytes()
    with io.StringIO(original.decode('utf-8-sig'), newline='') as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != HISTORY_FIELDS:
            raise ValueError('Song history has an unexpected header')
        rows = list(reader)
    for row in rows:
        if (set(row) != set(HISTORY_FIELDS) or any(v is None for v in row.values()) or
                row['action'] not in ('added', 'removed', 'version_removed') or
                not UID_PATTERN.fullmatch(row['song_uid'])):
            raise ValueError('Invalid song history record')
        try:
            dt.date.fromisoformat(row['date'])
        except ValueError as exc:
            raise ValueError('Invalid song history date') from exc
    return original, rows


def encode_history(original, rows):
    newline = '\r\n' if b'\r\n' in original else '\n'
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=HISTORY_FIELDS,
                            lineterminator=newline, extrasaction='raise')
    writer.writeheader()
    writer.writerows(rows)
    return (b'\xef\xbb\xbf' if original.startswith(b'\xef\xbb\xbf') else b'') + stream.getvalue().encode('utf-8')


def write_change(action, original, fields, rows, detail):
    """Apply a guarded catalogue change with a corresponding dated history event.

    Backup both files (where present), stage validated replacements, then commit.
    Never write to any source PDF. If the history replacement fails after the
    catalogue replacement, restore the original catalogue from its backup.
    """
    now = dt.datetime.now().astimezone()
    stamp = now.strftime('%Y%m%d_%H%M%S_%f')
    action_name = {'add_song': 'added', 'remove_song': 'removed'}.get(action)
    if not action_name:
        raise ValueError(f'Unrecognized catalogue change action: {action}')
    song = detail['song'] if action_name == 'added' else detail
    if action_name == 'added' and 'added_date' in fields:
        song['added_date'] = now.date().isoformat()
    updated = encode_catalogue(original, fields, rows)
    if updated == original:
        raise ValueError('No catalogue change requested')
    event = {'date': now.date().isoformat(), 'action': action_name,
             'song_uid': song['song_uid'], 'title': song['title'], 'key': song['key']}
    prior_history, history_rows = load_history()
    if any(row['action'] == event['action'] and row['song_uid'] == event['song_uid']
           for row in history_rows):
        raise ValueError(f"History already contains {event['action']} for {event['song_uid']}")
    next_history = encode_history(prior_history, history_rows + [event])

    backup_dir = OUTPUT / 'backups'
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / f'songs_before_{action}_{stamp}.csv'
    history_backup = backup_dir / f'song_history_before_{action}_{stamp}.csv'
    audit_path = OUTPUT / f'{action}_{stamp}.json'
    payload = {
        'action': action,
        'timestamp': now.isoformat(timespec='seconds'),
        'change': detail,
        'history_event': event,
        'catalogue_records_after': len(rows),
        'backup': str(backup_path),
        'history_backup': str(history_backup) if prior_history else None,
        'before_sha256': hashlib.sha256(original).hexdigest(),
        'after_sha256': hashlib.sha256(updated).hexdigest(),
        'source_pdfs_modified': False,
        'source_pdfs_deleted': False,
    }
    staged_csv = staged_history = staged_audit = None
    catalogue_committed = history_committed = False
    try:
        with backup_path.open('xb') as handle:
            handle.write(original)
            handle.flush()
            os.fsync(handle.fileno())
        if prior_history:
            with history_backup.open('xb') as handle:
                handle.write(prior_history)
                handle.flush()
                os.fsync(handle.fileno())
        with tempfile.NamedTemporaryFile('wb', dir=CATALOGUE.parent,
                                         prefix='.song_catalogue_', suffix='.csv',
                                         delete=False) as handle:
            staged_csv = Path(handle.name)
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        with tempfile.NamedTemporaryFile('wb', dir=HISTORY.parent,
                                         prefix='.song_history_', suffix='.csv',
                                         delete=False) as handle:
            staged_history = Path(handle.name)
            handle.write(next_history)
            handle.flush()
            os.fsync(handle.fileno())
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=OUTPUT,
                                         prefix='.song_audit_', suffix='.json',
                                         delete=False) as handle:
            staged_audit = Path(handle.name)
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        if CATALOGUE.read_bytes() != original or load_history()[0] != prior_history:
            raise RuntimeError('Catalogue or history changed during operation; refusing to overwrite')
        try:
            os.replace(staged_csv, CATALOGUE)
            staged_csv = None
            catalogue_committed = True
            os.replace(staged_history, HISTORY)
            staged_history = None
            history_committed = True
        except Exception:
            if catalogue_committed and not history_committed:
                with tempfile.NamedTemporaryFile('wb', dir=CATALOGUE.parent,
                                                 prefix='.song_rollback_', suffix='.csv',
                                                 delete=False) as handle:
                    rollback = Path(handle.name)
                    handle.write(original)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(rollback, CATALOGUE)
            raise
        os.replace(staged_audit, audit_path)
        staged_audit = None
    finally:
        for temporary in (staged_csv, staged_history, staged_audit):
            if temporary is not None and temporary.exists():
                temporary.unlink()
    return backup_path, audit_path
