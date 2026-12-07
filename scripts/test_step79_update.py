"""End-to-end synthetic Step 79 regression. Never requires copyrighted source PDFs."""
import csv
import datetime as dt
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
FIELDS = ['song_uid', 'id', 'key', 'position', 'toc_entry', 'title', 'artist', 'status',
          'source_pdf', 'key_source', 'capo_fret', 'chord_shapes_key', 'added_date']


def pdf(path, lines, blank_middle=False):
    with pymupdf.open() as document:
        page = document.new_page()
        for i, line in enumerate(lines):
            page.insert_text((50, 120 + 32*i), line, fontsize=11)
        if blank_middle:
            document.new_page()
            document.new_page().insert_text((50, 120),
                    'Spanish Pipedream SYNTHETIC PREFERRED PAGE THREE', fontsize=11)
        document.save(path)


def run(root, file, *args, success=True):
    result = subprocess.run([sys.executable, 'scripts/' + file, *args],
                            cwd=root, text=True, capture_output=True)
    if success:
        assert result.returncode == 0, result.stdout + result.stderr
    else:
        assert result.returncode != 0, (file, args, result.stdout, result.stderr)
    return result.stdout + result.stderr


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as file:
        return list(csv.DictReader(file))


def test():
    with tempfile.TemporaryDirectory(prefix='songbook_step79_') as directory:
        root = Path(directory)
        for subfolder in ('scripts', 'data/metadata', 'data/song_sheets/add_07_12_26', 'output', 'config'):
            (root/subfolder).mkdir(parents=True, exist_ok=True)
        for filename in ('build_songbook.py', 'step79_process_changes.py',
                         'song_catalogue.py', 'song_replacements.py',
                         'replace_song.py', 'add_song.py'):
            shutil.copyfile(HERE/filename, root/'scripts'/filename)
        rows = [{f: '' for f in FIELDS} for _ in range(326)]
        for i, row in enumerate(rows, 1):
            row.update(song_uid=f'S{i:05d}', key='G', position=str(i),
                       title=f'Excluded record {i}', status='exclude')
        assignments = {
            4: ('G','Clay Pigeons (John Prine)','Clay Pigeons.pdf'),
            44: ('G','Spanish Pipedream (John Prine)','Spanish Pipedream2.pdf'),
            161: ('A','Return of the Grievous Angel (Gram Parsons)',
                  'Return of the Grievous Angel-c.pdf'),
        }
        for number,(key,title,filename) in assignments.items():
            rows[number-1].update(key=key,title=title,toc_entry=title,
                                  source_pdf=filename,status='include',
                                  position=str(number), added_date='2026-11-16')
        rows[288].update(source_pdf='Stand My Ground.pdf')
        path=root/'data/metadata/songs.csv'
        with path.open('w', newline='', encoding='utf-8') as handle:
            writer=csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        history=root/'data/metadata/song_history.csv'
        history.write_text('date,action,song_uid,title,key\n'
                           '2026-11-19,added,S00316,Take Me to the River,E\n'
                           '2026-11-23,removed,S00316,Take Me to the River,E\n')
        sheets=root/'data/song_sheets'
        words='SYNTHETIC TEST MATERIAL WITH DISTINCT STRINGS CHECKING GUARDS AGAINST UNSAFE AUTOMATIC CONTENT REPLACEMENTS'
        pdf(sheets/'Clay Pigeons.pdf', [words+' OLD CLAY',words+' ORIGINAL CLAY'])
        pdf(sheets/'Return of the Grievous Angel-c.pdf', [words+' OLD RETURN',words+' ORIGINAL RETURN'])
        pdf(sheets/'Spanish Pipedream2.pdf', ['Spanish Pipedream EARLIER CHART PAGE ONE'], blank_middle=True)
        pdf(sheets/'Stand My Ground.pdf',['SYNTHETIC EXCLUDED DUPLICATE'])
        staging=sheets/'add_07_12_26'
        six=['Midnight_Special_G.pdf', 'The Werewolf - Michael Hurley - D.pdf',
             'The Slurf Song  - Michael Hurley - D-3.pdf',
             'The Hog of the Forsaken - Michael Hurley - D.pdf',
             'Clay Pigeons - G - Blaze Foley.pdf',
             'Return of the Grievous Angel - A - Gram Parsons.pdf']
        for number,filename in enumerate(six):
            pdf(staging/filename,[words+f' NEW DISTINCT SONG NUMBER {number}',
                                  words+f' CHORDS D G A {number}'])
        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                for p in staging.glob('*.pdf')}
        # Rewrite only the *temporary synthetic copy* of the batch's fixture
        # hashes and curated count. The installed production batch is unchanged.
        batch = root/'scripts/step79_process_changes.py'
        batch_source = batch.read_text()
        batch_source = batch_source.replace('included != 218', 'included != 3')
        batch_source = batch_source.replace(
            "if __name__ == '__main__':\n    main()",
            'EXPECTED = ' + repr(hashes) + "\n\nif __name__ == '__main__':\n    main()")
        batch.write_text(batch_source)
        catalogue_bytes=path.read_bytes()
        history_bytes=history.read_bytes()
        check=run(root,'step79_process_changes.py','--check')
        assert 'PASS:' in check
        assert path.read_bytes()==catalogue_bytes
        assert history.read_bytes()==history_bytes
        assert not (sheets/'Midnight_Special_G.pdf').exists()
        run(root,'replace_song.py','--uid','S00004', '--pdf',
            'Clay Pigeons - G - Blaze Foley.pdf','--apply',success=False)
        applied=run(root,'step79_process_changes.py','--apply')
        assert 'COMPLETE:' in applied, applied
        assert len(read_csv(path))==330
        byuid={r['song_uid']:r for r in read_csv(path)}
        assert byuid['S00004']['title']=='Clay Pigeons (Blaze Foley)'
        assert byuid['S00004']['source_pdf']=='Clay Pigeons - G - Blaze Foley.pdf'
        assert byuid['S00161']['source_pdf']=='Return of the Grievous Angel - A - Gram Parsons.pdf'
        selection=read_csv(root/'data/metadata/song_page_selections.csv')
        assert selection == [{'song_uid':'S00044', 'source_pdf':'Spanish Pipedream2.pdf', 'source_pages':'3'}]
        assert byuid['S00044']['added_date']=='2026-11-16'
        # Replacement provenance is maintained without rewriting original
        # added_date, but the printed replacement date must be current.
        assert byuid['S00004']['added_date']=='2026-11-16'
        assert byuid['S00161']['added_date']=='2026-11-16'
        assert [byuid[f'S{i:05d}']['key'] for i in range(327,331)]==['G','D','D','D']
        assert all(byuid[uid]['status']=='exclude' for uid in ('S00315','S00316','S00317'))
        assert len(read_csv(root/'data/metadata/song_replacements.csv'))==2
        events=read_csv(history)
        assert len(events)==7
        assert sum(ev['action']=='added' for ev in events)==5
        assert sum(ev['action']=='removed' for ev in events)==1
        assert events[-1]['title']=='Spanish Pipedream (first chart version)'
        assert events[-1]['date']==dt.date.today().isoformat()
        assert len(list((root/'output/backups').glob('songs_before_*.csv')))>=6
        for filename in six:
            assert (sheets/filename).is_file()
            assert hashlib.sha256((staging/filename).read_bytes()).hexdigest()==hashes[filename]
        run(root,'step79_process_changes.py','--check', success=False)
        run(root,'build_songbook.py')
        report=(root/'output/build_report.txt').read_text()
        for marker in ('Catalogue entries: 330','Curated charts: 7',
                       'Unreviewed PDFs included: 0', 'Recorded replacements: 2',
                       'Recorded additions: 5','Recorded removals: 1',
                       'OMITTED retired chart version: Spanish Pipedream2.pdf | source page 1 | S00044'):
            assert marker in report, (marker,report)
        with pymupdf.open(root/'output/songbook.pdf') as book:
            outline=book.get_toc()
            charts=[page-1 for level,name,page in outline if level==2]
            assert len(charts)==7
            toc_start=next(page-1 for level,name,page in outline if name=='Table of Contents')
            first_chart=min(charts)
            toc='\n'.join(book[p].get_text() for p in range(toc_start,first_chart))
            assert toc.index('The Hog of the Forsaken') < toc.index('The Slurf Song') < toc.index('The Werewolf')
            assert 'G001   ' not in toc
            assert toc.index('Clay Pigeons') < toc.index('Midnight Special') < toc.index('Spanish Pipedream')
            alpha=next(p-1 for level,name,p in outline if name=='Alphabetical Index')
            log=next(p-1 for level,name,p in outline if name=='Change Log')
            text='\n'.join(book[p].get_text() for p in range(first_chart,alpha))
            assert 'Spanish Pipedream SYNTHETIC PREFERRED PAGE THREE' in text
            assert 'Spanish Pipedream EARLIER CHART PAGE ONE' not in text
            assert 'A001' in text  # chart-header IDs retained
            current_date=dt.date.today().strftime('%b %d, %Y')
            replaced_pages=[book[page-1].get_text() for level,name,page in outline
                            if level == 2 and ('Clay Pigeons' in name or 'Return of the Grievous Angel' in name)]
            assert len(replaced_pages)==2
            assert all('Replaced ' + current_date in content for content in replaced_pages)
            assert 'Added Nov 16, 2026' in text  # unchanged Spanish Pipedream original date
            logtext='\n'.join(book[p].get_text() for p in range(log,len(book)))
            assert 'first chart version' in logtext
            destinations=[link['page'] for p in range(toc_start,first_chart)
                          for link in book[p].get_links() if link['kind']==pymupdf.LINK_GOTO]
            assert set(charts).issubset(destinations)
            for chart in charts:
                links={link['page'] for link in book[chart].get_links() if link['kind']==pymupdf.LINK_GOTO}
                assert toc_start in links and alpha in links
        # Fails closed for an out-of-range page selection. This information
        # lives in a dedicated metadata file, not a catalogue column.
        selection_path=root/'data/metadata/song_page_selections.csv'
        selections=read_csv(selection_path)
        selections[0]['source_pages']='4'
        with selection_path.open('w', newline='', encoding='utf-8') as handle:
            writer=csv.DictWriter(handle,fieldnames=list(selections[0]))
            writer.writeheader(); writer.writerows(selections)
        run(root,'build_songbook.py',success=False)
    print('PASS: synthetic guarded 4-add/2-reviewed-replacement/1-version-removal workflow;')
    print('      stable UIDs/provenance, dated replacement headers, source preservation, title order, links, log and selection guards')


if __name__=='__main__':
    test()
