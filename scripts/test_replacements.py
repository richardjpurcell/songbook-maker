"""Synthetic replacement regression: permanent IDs, retirement, history, navigation.

Uses only temporary generated charts, never private PDFs.
"""
import csv
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
FIELDS = ['song_uid', 'id', 'key', 'position', 'toc_entry', 'title', 'artist', 'status',
          'source_pdf', 'key_source', 'capo_fret', 'chord_shapes_key', 'added_date']


def pdf(path, contents):
    with pymupdf.open() as document:
        page = document.new_page()
        for j in range(3):
            page.insert_text((40, 110 + j*24), contents, fontsize=8)
        document.save(path)


def cmd(root, filename, *args, good=True):
    run = subprocess.run([sys.executable, 'scripts/' + filename, *args],
                         cwd=root, text=True, capture_output=True)
    if good:
        assert run.returncode == 0, run.stdout + run.stderr
    else:
        assert run.returncode != 0, run.stdout + run.stderr
    return run.stdout + run.stderr


def records(path):
    with path.open(newline='', encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def run():
    with tempfile.TemporaryDirectory(prefix='step78_replaces_') as directory:
        root = Path(directory)
        for folder in ['scripts', 'data/metadata', 'data/song_sheets', 'output', 'config']:
            (root / folder).mkdir(parents=True)
        for script in ['song_catalogue.py', 'song_replacements.py', 'replace_song.py',
                       'add_song.py', 'build_songbook.py', 'sync_catalogue.py']:
            shutil.copy2(HERE / script, root / 'scripts' / script)
        shutil.copy2(HERE.parent / 'config/songbook.json', root / 'config/songbook.json')
        for n in range(3):
            marker = 'SYNTHETIC VERIFIED ARRANGEMENT %s THIS IDENTICAL CHART CONTENT HAS LONG FORM UNIQUE WORDS AND VERSES' % n
            pdf(root / 'data/song_sheets' / f'Old{n}.pdf', marker)
            pdf(root / 'data/song_sheets' / f'New{n}.pdf', marker)
        pdf(root / 'data/song_sheets' / 'Other.pdf', 'UNRELATED NEW MUSIC and chords that intentionally do not match original chart content')
        pdf(root / 'data/song_sheets' / 'Different.pdf', 'DIFFERENT ARRANGEMENT WHICH IS NOT EQUIVALENT TO THE ORIGINAL MUSIC CHART LYRICS')
        source_hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in (root / 'data/song_sheets').glob('*.pdf')}
        rows = []
        for index in range(3):
            row = dict.fromkeys(FIELDS, '')
            row.update(song_uid=f'S{index+1:05d}', title=f'Synthetic song {index}',
                       toc_entry=f'Synthetic song {index}', key=['G', 'Em', 'D'][index],
                       position=str(1+index), status='include', source_pdf=f'Old{index}.pdf',
                       added_date='2026-11-16')
            rows.append(row)
        catalogue = root / 'data/metadata/songs.csv'
        with catalogue.open('w', newline='', encoding='utf-8-sig') as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\r\n')
            writer.writeheader()
            writer.writerows(rows)
        history = root / 'data/metadata/song_history.csv'
        history.write_text('date,action,song_uid,title,key\n2026-11-19,added,S00400,Another tune,E\n', encoding='utf-8')
        csv_before = catalogue.read_bytes()
        history_before = history.read_bytes()
        cmd(root, 'replace_song.py', '--uid', 'S00001', '--pdf', 'New0.pdf', '--check')
        assert catalogue.read_bytes() == csv_before
        assert not (root / 'data/metadata/song_replacements.csv').exists()
        cmd(root, 'replace_song.py', '--uid', 'S00001', '--pdf', 'Different.pdf', '--apply', good=False)
        cmd(root, 'replace_song.py', '--uid', 'S00001', '--pdf', 'Old0.pdf', '--apply', good=False)
        assert catalogue.read_bytes() == csv_before
        for index in range(3):
            uid = f'S{index+1:05d}'
            cmd(root, 'replace_song.py', '--uid', uid, '--pdf', f'New{index}.pdf', '--apply')
        result = records(catalogue)
        assert len(result) == 3
        for index, row in enumerate(result):
            assert row['song_uid'] == f'S{index+1:05d}'
            assert row['key'] == ['G', 'Em', 'D'][index]
            assert row['source_pdf'] == f'New{index}.pdf'
            assert row['added_date'] == '2026-11-16'
        register = root / 'data/metadata/song_replacements.csv'
        retired = records(register)
        assert len(retired) == 3
        assert [r['old_source_pdf'] for r in retired] == [f'Old{i}.pdf' for i in range(3)]
        assert all(r['date'] == dt.date.today().isoformat() for r in retired)
        assert history.read_bytes() == history_before
        backups = list((root / 'output/backups').glob('songs_before_replace_song_*.csv'))
        audits = list((root / 'output').glob('replace_song_*.json'))
        assert len(backups) == len(audits) == 3
        assert any(item.read_bytes() == csv_before for item in backups)
        assert all(json.loads(p.read_text())['source_pdfs_deleted'] is False for p in audits)
        cmd(root, 'replace_song.py', '--uid', 'S00001', '--pdf', 'New0.pdf', '--apply', good=False)
        cmd(root, 'add_song.py', '--pdf', 'Old0.pdf', '--title', 'Retired', '--key', 'G', '--apply', good=False)
        sync = cmd(root, 'sync_catalogue.py')
        assert 'Old0.pdf' not in sync and 'Old1.pdf' not in sync and 'Old2.pdf' not in sync
        cmd(root, 'build_songbook.py')
        report = (root / 'output/build_report.txt').read_text()
        assert 'Curated charts: 3' in report
        assert 'Unreviewed PDFs included: 2' in report
        assert 'Retired/replaced source PDFs: 3' in report
        assert 'Recorded replacements: 3' in report
        assert 'Unrepresented individual PDFs: 0' in report
        with pymupdf.open(root / 'output/songbook.pdf') as book:
            toc = book.get_toc()
            log_page = next(p-1 for _, name, p in toc if name == 'Change Log')
            assert book[log_page].get_text().count('Replaced') == 3
            assert all('Replaced ' + dt.date.today().strftime('%b %d, %Y')
                       in book[p-1].get_text()
                       for level, name, p in toc if level == 2 and p > 0 and
                       'Synthetic song' in name)
            assert len([1 for level, _, _ in toc if level == 2]) == 5
            for page in book:
                for link in page.get_links():
                    if link['kind'] == pymupdf.LINK_GOTO:
                        assert 0 <= link['page'] < len(book)
        for name, digest in source_hashes.items():
            assert hashlib.sha256((root / 'data/song_sheets' / name).read_bytes()).hexdigest() == digest
    print('PASS: three audited replacements, stable UIDs/historical dates, current replacement header dates, retired sources,')
    print('      no duplicate Unreviewed charts, log/navigation, and original PDF privacy')


if __name__ == '__main__':
    run()
