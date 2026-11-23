#!/usr/bin/env python3
"""Synthetic regression for three dated removals under an unchanged publication edition.

No private source PDFs are accessed or modified.
"""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent


def run(root, script, *args, expect_success=True):
    process = subprocess.run([sys.executable, f'scripts/{script}', *args], cwd=root,
                             capture_output=True, text=True)
    if expect_success:
        assert process.returncode == 0, process.stdout + process.stderr
    else:
        assert process.returncode != 0, (script, args, process.stdout)
    return process.stdout + process.stderr


def make_pdf(path, label):
    with pymupdf.open() as doc:
        doc.new_page(width=612, height=792).insert_text((75, 150), label, fontsize=18)
        doc.save(path)


def test_removals():
    with tempfile.TemporaryDirectory(prefix='songbook_same_edition_') as tmp:
        root = Path(tmp)
        for sub in ('scripts', 'config', 'data/metadata', 'data/song_sheets', 'output'):
            (root / sub).mkdir(parents=True)
        for filename in ('build_songbook.py', 'remove_song.py', 'song_catalogue.py'):
            shutil.copyfile(HERE / filename, root / 'scripts' / filename)
        (root / 'config/songbook.json').write_text(
            json.dumps({'title': 'Synthetic Songbook', 'major_version': 1}), encoding='utf-8')
        existing = [
            ('S00001', 'Retained Chart', 'A', 'Keep.pdf', '1'),
            ('S00315', 'Midnight Special (Regular Chorus)', 'G',
             'Midnight_Special_Regular_Chorus_G.pdf', '108'),
            ('S00316', 'Take Me to the River', 'E',
             'Take_Me_To_The_River_E_Chord_Sheet.pdf', '93'),
            ('S00317', 'Take Me to the River (Talking Heads)', 'E',
             'Take_Me_To_The_River_Talking_Heads_E_Chord_Sheet.pdf', '94'),
        ]
        fields = ['song_uid', 'title', 'key', 'status', 'source_pdf', 'position',
                  'added_date']
        with (root / 'data/metadata/songs.csv').open('w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for uid, title, key, filename, position in existing:
                writer.writerow({'song_uid': uid, 'title': title, 'key': key, 'status': 'include',
                                 'source_pdf': filename, 'position': position,
                                 'added_date': '2026-11-16' if uid != 'S00316' and uid != 'S00317'
                                 else '2026-11-19'})
                make_pdf(root / 'data/song_sheets' / filename, title)
        history_path = root / 'data/metadata/song_history.csv'
        with history_path.open('w', encoding='utf-8', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(['date', 'action', 'song_uid', 'title', 'key'])
            writer.writerow(['2026-11-19', 'added', 'S00316', 'Take Me to the River', 'E'])
            writer.writerow(['2026-11-19', 'added', 'S00317',
                             'Take Me to the River (Talking Heads)', 'E'])

        run(root, 'build_songbook.py')
        state_path = root / 'output/publication_state.json'
        previous = json.loads(state_path.read_text(encoding='utf-8'))
        # An established edition, simulated without any private publication.
        previous['revision'] = 5
        state_path.write_text(json.dumps(previous), encoding='utf-8')

        catalogue_path = root / 'data/metadata/songs.csv'
        original_bytes = catalogue_path.read_bytes()
        history_bytes = history_path.read_bytes()
        for uid, *_ in existing[1:]:
            preview = run(root, 'remove_song.py', '--uid', uid, '--check')
            assert f'Permanent UID: {uid}' in preview
        assert catalogue_path.read_bytes() == original_bytes
        assert history_path.read_bytes() == history_bytes
        for uid, *_ in existing[1:]:
            applied = run(root, 'remove_song.py', '--uid', uid, '--apply')
            assert 'APPLIED:' in applied
            run(root, 'remove_song.py', '--uid', uid, '--apply', expect_success=False)

        with catalogue_path.open(encoding='utf-8', newline='') as handle:
            rows = {r['song_uid']: r for r in csv.DictReader(handle)}
        assert len(rows) == 4
        assert rows['S00001']['status'] == 'include'
        for uid, _, _, filename, _ in existing[1:]:
            assert rows[uid]['status'] == 'exclude'
            assert rows[uid]['source_pdf'] == filename
            assert (root / 'data/song_sheets' / filename).is_file()
        with history_path.open(encoding='utf-8', newline='') as handle:
            events = list(csv.DictReader(handle))
        assert len(events) == 5
        assert [e['action'] for e in events] == ['added', 'added', 'removed', 'removed', 'removed']
        assert [e['song_uid'] for e in events[-3:]] == ['S00315', 'S00316', 'S00317']
        assert all(e['date'] and len(e['date']) == 10 for e in events)

        # A mismatched version must fail before replacing the existing PDF.
        before_pdf = (root / 'output/songbook.pdf').read_bytes()
        error = run(root, 'build_songbook.py', '--keep-version', '1.4', expect_success=False)
        assert 'saved version is 1.5' in error
        assert (root / 'output/songbook.pdf').read_bytes() == before_pdf
        assert json.loads(state_path.read_text()) == previous

        run(root, 'build_songbook.py', '--keep-version', '1.5')
        locked = json.loads(state_path.read_text())
        assert locked['major_version'] == 1 and locked['revision'] == 5
        assert locked['fingerprint'] != previous['fingerprint']
        report = (root / 'output/build_report.txt').read_text(encoding='utf-8')
        for text in ('Publication version: 1.5', 'Catalogue entries: 4',
                     'Curated charts: 1', 'Unreviewed PDFs included: 0',
                     'Recorded additions: 2', 'Recorded removals: 3',
                     'Unrepresented individual PDFs: 0'):
            assert text in report, text
        with pymupdf.open(root / 'output/songbook.pdf') as book:
            assert 'Version 1.5' in book[0].get_text()
            outlines = book.get_toc()
            chart_outline = [(level, title) for level, title, _ in outlines if level == 2]
            assert len(chart_outline) == 1, chart_outline
            assert 'Retained Chart' in chart_outline[0][1]
            log_index = next(page - 1 for level, title, page in outlines
                             if title == 'Change Log')
            log_text = book[log_index].get_text()
            assert log_text.count('Removed') >= 3, log_text
            assert 'Midnight Special' in log_text and 'Take Me to the River' in log_text
            assert 'Added' in log_text
            for page in book:
                for link in page.get_links():
                    if link['kind'] == pymupdf.LINK_GOTO:
                        assert 0 <= link['page'] < len(book)
        run(root, 'build_songbook.py')
        assert json.loads(state_path.read_text()) == locked

        # A subsequent unrelated change, without the lock, increments as usual.
        make_pdf(root / 'data/song_sheets/Keep.pdf', 'Modified Chart')
        run(root, 'build_songbook.py')
        assert json.loads(state_path.read_text())['revision'] == 6

    print('PASS: 3 UID removals, preserved PDFs/catalogue, 2 adds + 3 removals logged,')
    print('      exact-version lock, working links, unchanged rebuild, normal later increment')


if __name__ == '__main__':
    test_removals()
