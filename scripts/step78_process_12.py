#!/usr/bin/env python3
"""Guarded Step 78 batch: replace 3 existing charts and add 9 distinct songs.

Run from the songbook_maker project root:
    python scripts/step78_process_12.py --check
    python scripts/step78_process_12.py --apply

Never deletes or edits any source PDF. --apply requires all twelve exact
filenames and all three confirmed text matches before the first change.
Each operation has its own backup and JSON audit for recovery if interrupted.
"""
import argparse
import csv
import hashlib
import subprocess
import sys
import unicodedata
from pathlib import Path

import pymupdf

# Existing permanent identifiers are preserved for these three replacements.
REPLACE = [
    ('S00023', 'I WANNA BE LIKE YOU-3.pdf'),
    ('S00202', 'Fare Thee Well (Dink’s Song) 2 - in G.pdf'),
    ('S00203', 'My Favorite Things.pdf'),
]

# Filename, title, key, artist. Exact curly apostrophe in D-key file matters.
ADD = [
    ('Laughing River (Greg Brown) - in E.pdf', 'Laughing River (E arrangement)', 'E', 'Greg Brown'),
    ('Fare Thee Well - in C.pdf', 'Fare Thee Well (C arrangement)', 'C', ''),
    ('Dixie Chicken in C.pdf', 'Dixie Chicken (C arrangement)', 'C', 'Little Feat'),
    ('Paradise - Prine - C.pdf', 'Paradise (John Prine, C arrangement)', 'C', 'John Prine'),
    ('Fare Thee Well - Dink’s Song 2 - D.pdf', 'Fare Thee Well (Dink’s Song, D arrangement)', 'D', ''),
    ('Caroline - OCMS - v2.pdf', 'Caroline (Old Crow Medicine Show, v2)', 'D', 'Old Crow Medicine Show'),
    ('In Hell Ill be in Good Company - Dead South - G.pdf', "In Hell I'll Be in Good Company (G arrangement)", 'G', 'The Dead South'),
    ('Dear Someone.pdf', 'Dear Someone', 'G', 'Gillian Welch'),
    ('45 Years.pdf', '45 Years', 'G', 'Stan Rogers'),
]


def text_fingerprint(path):
    with pymupdf.open(path) as pdf:
        if not pdf.is_pdf or pdf.needs_pass or pdf.page_count < 1:
            raise ValueError('Not a readable nonempty PDF')
        words = ''.join(unicodedata.normalize('NFKC', ' '.join(
            pg.get_text('text') for pg in pdf)).casefold().split())
        return hashlib.sha256(words.encode()).hexdigest() if len(words) >= 80 else None


def invoke(root, script, args, mode):
    command = [sys.executable, str(root / 'scripts' / script), *args, f'--{mode}']
    result = subprocess.run(command, cwd=root, text=True, capture_output=True)
    print(result.stdout.rstrip(), flush=True)
    if result.returncode:
        print(result.stderr.rstrip(), file=sys.stderr, flush=True)
    return result.returncode == 0


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    root = Path.cwd()
    sheets = root / 'data/song_sheets'
    catalogue = root / 'data/metadata/songs.csv'
    if not all(path.is_file() for path in [catalogue, root / 'scripts/add_song.py',
                                             root / 'scripts/replace_song.py']):
        parser.error('Run from the root of the updated songbook_maker repository')
    with catalogue.open(newline='', encoding='utf-8-sig') as handle:
        existing = list(csv.DictReader(handle))
    included = [r for r in existing if r.get('status', '').strip().lower() == 'include']
    known_fp = {}
    for row in included:
        name = row.get('source_pdf', '')
        path = sheets / name
        if path.is_file() and not path.is_symlink():
            try:
                fp = text_fingerprint(path)
                if fp:
                    known_fp.setdefault(fp, []).append(row['song_uid'])
            except Exception:
                pass
    print('STEP 78 — ' + ('PREVIEW 12 CANDIDATES' if args.check else 'PRECHECK BEFORE APPLY'), flush=True)
    print('3 replacements (same UID) + 9 new arrangements; source PDFs unchanged.\n', flush=True)
    problems = []
    seen_new_fp = {}
    for index, (uid, filename) in enumerate(REPLACE, 1):
        print(f'[{index}/12] REPLACE {uid} <- {filename}', flush=True)
        if not invoke(root, 'replace_song.py', ['--uid', uid, '--pdf', filename], 'check'):
            problems.append(f'Replacement validation failed: {uid} / {filename}')
    for index, (filename, title, key, artist) in enumerate(ADD, 4):
        print(f'[{index}/12] ADD {title} ({key}) <- {filename}', flush=True)
        path = sheets / filename
        if not path.is_file() or path.is_symlink():
            problems.append(f'Not found as exact regular file: {filename}')
            continue
        try:
            fp = text_fingerprint(path)
            if fp is not None and fp in known_fp:
                problems.append(f'New candidate matches included content {known_fp[fp]}: {filename}')
            if fp is not None and fp in seen_new_fp:
                problems.append(f'New candidates have duplicate content: {seen_new_fp[fp]} / {filename}')
            if fp:
                seen_new_fp[fp] = filename
        except Exception as error:
            problems.append(f'Cannot inspect {filename}: {error}')
            continue
        cmd = ['--pdf', filename, '--title', title, '--key', key]
        if artist:
            cmd += ['--artist', artist]
        if not invoke(root, 'add_song.py', cmd, 'check'):
            problems.append(f'Add validation failed: {filename}')
    if problems:
        print('\nNO CHANGES APPLIED. Resolve all precheck errors:', file=sys.stderr)
        for issue in problems:
            print(' - ' + issue, file=sys.stderr)
        return 1
    if args.check:
        print('\nPASS: all twelve candidates ready; no files changed.')
        print('Next: python scripts/step78_process_12.py --apply')
        return 0
    print('\nALL TWELVE PRECHECKS PASSED; applying individual audited operations.', flush=True)
    completed = 0
    for uid, filename in REPLACE:
        print(f'APPLY replacement {uid} <- {filename}', flush=True)
        if not invoke(root, 'replace_song.py', ['--uid', uid, '--pdf', filename], 'apply'):
            print(f'STOP: {completed} operations succeeded. Do not run the full batch again. '
                  'Review catalogue/audits to resume individually.', file=sys.stderr)
            return 1
        completed += 1
    for filename, title, key, artist in ADD:
        print(f'APPLY add {title} <- {filename}', flush=True)
        cmd = ['--pdf', filename, '--title', title, '--key', key]
        if artist:
            cmd += ['--artist', artist]
        if not invoke(root, 'add_song.py', cmd, 'apply'):
            print(f'STOP: {completed} operations succeeded. Do not run the full batch again. '
                  'Review catalogue/audits to resume individually.', file=sys.stderr)
            return 1
        completed += 1
    print('\nDONE: 3 replacements and 9 new arrangements. All sources remain local.')
    print('Next: python scripts/build_songbook.py')
    return 0


if __name__ == '__main__':
    raise SystemExit(run())
