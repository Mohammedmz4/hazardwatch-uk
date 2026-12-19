"""Execute notebook cells against an isolated genuine LFB example."""
import os
import sqlite3
import tempfile
from pathlib import Path
import nbformat
from IPython.display import display
from hazardwatch.etl import clean, publish, read
from hazardwatch.reports import ingest

root = Path.cwd()
book = nbformat.read('notebooks/london.ipynb', as_version=4)
nbformat.validate(book)
with tempfile.TemporaryDirectory() as folder:
    os.chdir(folder)
    Path('data').mkdir()
    with sqlite3.connect('data/hazardwatch.sqlite') as db:
        ingest(db, root / 'tests/reports.csv')
        publish(clean(read(root / 'tests/lfb.csv')), db, months=1)
    db.close()
    for cell in book.cells:
        if cell.cell_type == 'code':
            exec(cell.source)
    os.chdir(root)
