"""Build one portable handover from trusted repository Markdown using Mistune 3."""
import base64
from html import escape
from pathlib import Path
import re

import mistune

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT/'docs'
FILES = {
    'Handover': DOCS/'HANDOVER.md',
    'Project': ROOT/'README.md',
    'Architecture': DOCS/'ARCHITECTURE.md',
    'Models': ROOT/'PHASE5.md',
    'Incidents': DOCS/'INGESTION.md',
    'Cloud': ROOT/'CLOUD.md',
    'Weather': ROOT/'WEATHER.md',
    'Gauges': ROOT/'ENVIRONMENT.md',
    'Recovery': ROOT/'OPERATIONS.md',
}
REPO = 'https://github.com/Mohammedmz4/hazardwatch-uk/blob/main/'
STYLE = """
*{box-sizing:border-box}body{margin:0;background:#edf3f3;color:#163449;font:16px/1.6 system-ui}
nav{background:#102d40;padding:14px 5%;display:flex;gap:16px;flex-wrap:wrap}
nav a{color:#9de8de;text-decoration:none;font-weight:600}a{color:#046e69}h1,h2,h3{line-height:1.2}
section{max-width:1020px;margin:24px auto;background:white;padding:clamp(15px,4vw,48px);border-radius:12px;overflow-wrap:anywhere}
h1{margin-top:0}h2{margin-top:1.7em;color:#02665b}img{max-width:100%;height:auto}
table{border-collapse:collapse;width:100%;font-size:0.92em}td,th{padding:9px;text-align:left;border:1px solid #d6e4e5;vertical-align:top}
th{background:#def2ed}pre{padding:16px;background:#102d40;color:white;overflow:auto;border-radius:8px}
code{font-size:.92em}p code,td code,li code{background:#eef5f6}pre code{background:transparent}
@media print{nav,.top{display:none}section{break-before:page;margin:0;padding:0}section:first-of-type{break-before:auto}
body{font-size:10pt;background:white}tr,pre,img{break-inside:avoid}h1,h2,h3{break-after:avoid}pre{white-space:pre-wrap;color:#163449;background:#eef5f6}}
"""


def main():
    render = mistune.create_markdown(plugins=['table'])
    image = base64.b64encode((DOCS/'architecture.svg').read_bytes()).decode()
    sections = []
    for title, path in FILES.items():
        def link(match):
            target = match.group(1)
            if '://' in target or target.startswith('#'):
                return match.group()
            local = (path.parent/target).resolve()
            if not local.exists():
                raise ValueError(f'Missing link {target}')
            dest = next(('#'+k for k,v in FILES.items() if v==local),None)
            return 'href="'+(dest or REPO+local.relative_to(ROOT).as_posix())+'"'

        content = re.sub('href="([^"]+)"',link,render(path.read_text()))
        content = content.replace('src="docs/architecture.svg"','src="architecture.svg"')
        content = content.replace('src="architecture.svg"',f'src="data:image/svg+xml;base64,{image}"')
        sections.append(f'<section id="{title}">{content}<a class="top" href="#top">Back to contents</a></section>')
    nav = ''.join(f'<a href="#{k}">{escape(k)}</a>' for k in FILES)
    out = ROOT/'data/handover/HazardWatch-London.html'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text('<!doctype html><html lang="en"><meta charset="utf-8">'
                   '<meta name="viewport" content="width=device-width,initial-scale=1">'
                   f'<title>HazardWatch London · Handover</title><style>{STYLE}</style>'
                   f'<nav id="top">{nav}</nav>'+''.join(sections)+'</html>')
    print(out)


if __name__=='__main__':
    main()
