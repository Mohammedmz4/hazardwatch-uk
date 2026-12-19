"""Consistent local SQLite backups using the online backup API."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import tempfile
from contextlib import closing


def snapshot(src, folder):
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    dest = folder/f'{src.stem}-{stamp}.sqlite'
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with closing(sqlite3.connect(src.resolve().as_uri()+'?mode=ro',uri=True)) as source, \
                closing(sqlite3.connect(path)) as output:
            source.backup(output,pages=512)
            if output.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise ValueError('Invalid backup')
        os.replace(path,dest)
        return dest
    finally:
        path.unlink(missing_ok=True)


if __name__ == '__main__':
    for filename in ('hazardwatch.sqlite','floods.sqlite'):
        src = Path('data')/filename
        if filename == 'floods.sqlite' and not src.exists():
            continue
        print(snapshot(src,Path('data/backups')))
