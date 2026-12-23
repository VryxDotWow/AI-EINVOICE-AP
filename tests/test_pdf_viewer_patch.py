from pathlib import Path

html = Path(__file__).parents[1] / 'frontend' / 'index.html'
source = html.read_text(encoding='utf-8')
assert 'async function openDarkPdf(url,title)' in source
assert "fetch(url,{method:'GET',credentials:'same-origin',cache:'no-store'})" in source
assert "String.fromCharCode(...signature)==='%PDF-'" in source
assert 'Unable to open original file' in source
assert "base+'/file'" in source
print('Sequence 126 PDF viewer static regression checks passed')
