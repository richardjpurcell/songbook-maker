"""Synthetic, noncopyrighted metadata-only test of one-time date initialization."""
import csv
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = ['song_uid', 'id', 'key', 'position', 'toc_entry', 'title', 'artist',
          'status', 'source_pdf', 'key_source', 'capo_fret', 'chord_shapes_key']


def run(root, flag, success=True):
    result = subprocess.run([sys.executable, 'scripts/initialize_song_dates.py', flag],
                            cwd=root, capture_output=True, text=True)
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    return result.stdout + result.stderr


def records(path):
    with path.open(encoding='utf-8', newline='') as handle:
        return list(csv.DictReader(handle))


def exercise():
    with tempfile.TemporaryDirectory(prefix='songbook_date_migration_') as tmp:
        root = Path(tmp)
        for folder in ('scripts', 'data/metadata', 'output'):
            (root / folder).mkdir(parents=True)
        for script in ('initialize_song_dates.py', 'song_catalogue.py'):
            shutil.copyfile(HERE / script, root / 'scripts' / script)
        catalogue = root / 'data/metadata/songs.csv'
        with catalogue.open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            for i in range(1, 318):
                status = 'include' if i <= 210 or i >= 316 else 'exclude'
                writer.writerow({'song_uid': f'S{i:05d}', 'id': '', 'key': 'G',
                                 'position': str(i), 'title': f'Example Chart {i:03d}',
                                 'status': status, 'source_pdf': f'Synthetic_{i:03d}.pdf'})
        original = catalogue.read_bytes()
        sha = hashlib.sha256(original).hexdigest()
        migration = root / 'scripts/initialize_song_dates.py'
        source = migration.read_text()
        assert "EXPECTED_SHA256 = '9e7db6" in source
        migration.write_text(source.replace('9e7db6c88f078a4c8eafeacc656760fe04135ccd35b654dd4493ab5cfa524a83', sha))
        preview = run(root, '--check')
        assert '210 older included charts -> 2026-11-16' in preview
        assert catalogue.read_bytes() == original
        assert not (root / 'data/metadata/song_history.csv').exists()
        run(root, '--apply')
        updated = records(catalogue)
        assert len(updated) == 317
        assert all(row['added_date'] == '2026-11-16' for row in updated[:210])
        assert all(not row['added_date'] for row in updated[210:315])
        assert all(row['added_date'] == '2026-11-19' for row in updated[315:])
        history = records(root / 'data/metadata/song_history.csv')
        assert [(e['date'], e['action'], e['song_uid']) for e in history] == [
            ('2026-11-19', 'added', 'S00316'), ('2026-11-19', 'added', 'S00317')]
        backup = list((root / 'output/backups').glob('songs_before_date_migration_*.csv'))
        assert len(backup) == 1 and backup[0].read_bytes() == original
        assert len(list((root / 'output').glob('initialize_song_dates_*.json'))) == 1
        run(root, '--apply', success=False)
        assert records(catalogue) == updated
        print('PASS: synthetic 317-record guarded migration; 210 legacy baseline dates,')
        print('      2 independently dated additions; preview/backups/audit/repeat refusal')


if __name__ == '__main__':
    exercise()
