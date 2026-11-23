"""Persistent records of replaced PDF sources (never deletes or edits PDFs).

The replacement register identifies retired source filenames so they cannot be
resurrected in the Unreviewed section or reimported by catalogue synchronization.
"""
import csv
import datetime as dt
import io
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPLACEMENTS = ROOT / 'data' / 'metadata' / 'song_replacements.csv'
FIELDS = ['date', 'song_uid', 'title', 'key', 'old_source_pdf', 'new_source_pdf']


def filename_valid(name):
    return (bool(name) and Path(name).name == name and
            name not in ('.', '..') and '/' not in name and '\\' not in name and
            Path(name).suffix.lower() == '.pdf')


def load_replacements():
    if REPLACEMENTS.is_symlink():
        raise ValueError('Refusing symlinked song replacement register')
    if not REPLACEMENTS.exists():
        return b'', []
    original = REPLACEMENTS.read_bytes()
    with io.StringIO(original.decode('utf-8-sig'), newline='') as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != FIELDS:
            raise ValueError('song_replacements.csv has an unexpected header')
        rows = list(reader)
    used = set()
    for row in rows:
        if (set(row) != set(FIELDS) or any(value is None for value in row.values()) or
                not row['song_uid'].startswith('S') or not row['song_uid'][1:].isdigit() or
                len(row['song_uid']) < 6 or
                not filename_valid(row['old_source_pdf']) or
                not filename_valid(row['new_source_pdf']) or
                row['old_source_pdf'] == row['new_source_pdf']):
            raise ValueError('Invalid song replacement record')
        dt.date.fromisoformat(row['date'])
        if row['old_source_pdf'] in used:
            raise ValueError('Duplicate retired filename in song replacement register')
        used.add(row['old_source_pdf'])
    return original, rows


def encode_replacements(original, rows):
    newline = '\r\n' if b'\r\n' in original else '\n'
    text = io.StringIO(newline='')
    writer = csv.DictWriter(text, fieldnames=FIELDS, extrasaction='raise', lineterminator=newline)
    writer.writeheader()
    writer.writerows(rows)
    return (b'\xef\xbb\xbf' if original.startswith(b'\xef\xbb\xbf') else b'') + text.getvalue().encode('utf-8')
