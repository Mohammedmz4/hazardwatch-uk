"""Execute trusted repository notebooks in-process, saving HTML and notebook outputs."""
import base64
import html
import io
import json
import os
from contextlib import redirect_stdout
import nbformat as nb
from matplotlib.figure import Figure
from hazardwatch.study import ROOT, DATA, load

BOOKS = ROOT/'notebooks/phase3'
OUT = DATA/'report'


def polygon(text):
    geo=json.loads(text)
    polys=geo['coordinates'] if geo['type']=='MultiPolygon' else [geo['coordinates']]
    return ''.join('M'+'L'.join(f'{(x+.54)*700:.2f},{(51.74-y)*1120:.2f}' for x,y,*_ in ring)+'Z'
                   for p in polys for ring in p)


def write_map():
    q=load('quality').iloc[0]
    content=dict(grid=json.loads(load('grid').to_json(orient='records')),boroughs=[],
                 range=f'{q.first_day} to {q.last_day} · {q.incidents:,} London attendances')
    if (DATA/'boundaries.csv').exists():
        b=load('boroughs').merge(load('boundaries'),validate='one_to_one')
        b=b.merge(load('exposure')[['borough','population_2021']].drop_duplicates(),validate='one_to_one')
        b['rate']=b.incidents*365.25*100000/q.observed_days/b.population_2021
        b['path']=b.pop('geom').map(polygon)
        content['boroughs']=json.loads(b.to_json(orient='records'))
    raw=json.dumps(content).replace('<',r'\u003c')
    (OUT/'map.html').write_text((BOOKS/'map.html').read_text().replace('__DATA__',raw))


def execute(path):
    book=nb.read(path,as_version=4)
    scope={}
    section=[]
    def capture(value):
        if isinstance(value,Figure):
            buf=io.BytesIO()
            value.savefig(buf,format='png',bbox_inches='tight')
            data={'image/png':base64.b64encode(buf.getvalue()).decode()}
            section.append('<img alt="Analysis chart" src="data:image/png;base64,'+data['image/png']+'">')
        else:
            data={'text/html':value.to_html(border=0),'text/plain':value.to_string()}
            section.append('<div class="scroll">'+data['text/html']+'</div>')
        cell.outputs.append(nb.v4.new_output('display_data',data=data))
    n=0
    for cell in book.cells:
        if cell.cell_type=='markdown':
            title,_,body=cell.source.partition('\n')
            tag='h3' if title.startswith('##') else 'h2'
            section.append(f'<{tag}>'+html.escape(title.lstrip('# '))+f'</{tag}><p>'+html.escape(body)+'</p>')
            continue
        n+=1
        cell.execution_count=n
        cell.outputs=[]
        buf=io.StringIO()
        scope['display']=capture
        with redirect_stdout(buf):
            exec(compile(cell.source,str(path),'exec'),scope)
        if buf.getvalue():
            cell.outputs.append(nb.v4.new_output('stream',name='stdout',text=buf.getvalue()))
            section.append('<pre>'+html.escape(buf.getvalue())+'</pre>')
    nb.validate(book)
    nb.write(book,OUT/path.name)
    print(path.name,n,'cells')
    return ''.join(section)


def build():
    if os.getenv('NEON_DATABASE_URL'):
        raise ValueError('Run reporting separately without database credentials')
    OUT.mkdir(parents=True,exist_ok=True)
    write_map()
    names=['Coverage','Timing','Weather','Geography','Hazards','Statistics']
    nav=' '.join(f'<a href="#s{i}">{name}</a>' for i,name in enumerate(names))
    text="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>HazardWatch UK | London incident study</title><style>
    body{margin:auto;max-width:990px;padding:3vw;background:#f3f7f7;color:#163549;font:16px/1.6 system-ui}
    header{background:#12324a;color:white;padding:32px;border-top:6px solid #20aa99}
    h1,h2{letter-spacing:-1px;line-height:1.2}h2{font-size:30px}h3{color:#00736c}
    a{color:#00736c;margin-right:18px}nav{padding:18px 0}header a{color:#9de5da}
    section{background:white;padding:4%;margin-bottom:24px}img{max-width:100%}
    table{border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
    th,td{padding:5px 10px;border-bottom:1px solid #d7e2e3;text-align:right}
    tr:nth-child(even){background:#f4f7f9}.scroll{overflow:auto;margin:14px 0}
    pre{white-space:pre-wrap;background:#ebf6f5;padding:12px;font:14px/1.6 monospace}
    @media print{section{break-before:page}img,table{break-inside:avoid}}
    </style><header>HAZARDWATCH UK / PHASE 03<h1>London emergency attendances</h1>
    <p>Service demand, weather and geographic patterns</p><a href="map.html">Open the interactive map ↗</a></header>"""
    text+='<nav>'+nav+'</nav>'
    q=load('quality').iloc[0]
    d=load('daily')
    focus=d.loc[d.flooding.idxmax()]
    peak=load('hourly').groupby('hr').incidents.sum()
    text+=f'''<section><h3>Reading the snapshot</h3>
    <p><strong>{q.incidents:,} attendances on {q.observed_days:,} observed days</strong> · {q.first_day} to {q.last_day}</p>
    <p>The busiest hour began at {int(peak.idxmax()):02d}:00 London time. The highest daily flooding count was {int(focus.flooding):,} on {html.escape(str(focus.day))}.</p>
    <p>Edition · {'Neon with borough weather and population rates' if (DATA/'exposure.csv').exists() else 'Local London sample with Heathrow monthly weather. Borough rates and daily ERA5 observations require the Neon edition.'}</p></section>'''
    for i,path in enumerate(sorted(BOOKS.glob('*.ipynb'))):
        text+=f'<section id="s{i}">'+execute(path)+'</section>'
    text+='<footer>London Fire Brigade via London Datastore · GOV.UK bank holidays · Met Office Heathrow · ONS Census 2021 · ERA5 via Open-Meteo where available. See PHASE3.md for methods and attribution.</footer></html>'
    (OUT/'index.html').write_text(text)


if __name__=='__main__':
    build()
