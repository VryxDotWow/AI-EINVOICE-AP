from pathlib import Path
import ast, threading, time, subprocess, zipfile, shutil, sys, tempfile, re
ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'backend/ap_invoice_purge.py').read_text(encoding='utf-8')
tree=ast.parse(source)
names={'_set_progress','_progress_snapshot','_run_command_with_progress','_copy_invoice_archive_members'}
funcs=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names]
ns={'Path':Path,'threading':threading,'time':time,'subprocess':subprocess,'zipfile':zipfile,'shutil':shutil}
exec(compile(ast.Module(body=funcs,type_ignores=[]),'<seq236 helpers>','exec'),ns)
ns['_PROGRESS_LOCK']=threading.Lock()
ns['_PROGRESS']={'running':False,'stage':'Idle','current':0,'total':0,'message':'','started':None,'started_monotonic':None,'updated':None,'elapsed_seconds':0,'finished_at':None}
# Test monotonic elapsed clock remains live and retained after finish.
ns['_set_progress']('Test stage',1,2,'working')
time.sleep(1.15)
assert ns['_progress_snapshot']()['elapsed_seconds'] >= 1
ns['_set_progress']('Done',2,2,'finished',running=False)
assert ns['_progress_snapshot']()['elapsed_seconds'] >= 1
# Test external command heartbeat while the command is still running.
heartbeats=[]
ns['_set_progress']=lambda stage,current,total,message,running=True: heartbeats.append((stage,message,running))
cp=ns['_run_command_with_progress']([sys.executable,'-c','import time; time.sleep(2)'],env=None,timeout=5,stage='Fake PostgreSQL',current=3,total=10,message='Export')
assert cp.returncode==0 and heartbeats and 'Still running' in heartbeats[0][1]
# Test streaming invoice members into final ZIP and progress counts.
with tempfile.TemporaryDirectory() as td:
    td=Path(td); src=td/'invoice-files.zip'; out=td/'combined.zip'
    with zipfile.ZipFile(src,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('invoice-files/Approved-Documents/a.pdf',b'pdf-content')
        z.writestr('invoice-files/Extracted-Text/b.txt',b'text-content')
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as bundle:
        copied=ns['_copy_invoice_archive_members'](src,bundle)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None and copied==2
        assert z.read('invoice-files/Approved-Documents/a.pdf')==b'pdf-content'
        assert z.read('invoice-files/Extracted-Text/b.txt')==b'text-content'
# Frontend regression: variable used in catch/finally is declared outside try.
html=(ROOT/'frontend/index.html').read_text(encoding='utf-8')
script='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',html,re.S|re.I))
click=script[script.index("document.getElementById('runInvoiceBackup')?.addEventListener('click'"):]
assert click.index('let finalElapsedSeconds=0;') < click.index('  try{')
assert 'Elapsed before stop: '+"'+finalElapsedSeconds+" in click
assert 'setInvoiceBusy(false);setInvoiceElapsed(measured);b.textContent=\'START INVOICE BACKUP\';' in click
assert 'invoiceProgressServerElapsed' in click
# Backend workflow retains before/after refresh and sync; no destructive SQL in worker.
worker=source.split('def _perform_invoice_backup',1)[1].split('@app.post("/api/admin/invoice-purge/backup")',1)[0]
assert worker.count('refresh_views()')==2 and worker.count('sync_from_database()')==2
assert 'DELETE FROM' not in worker.upper() and 'TRUNCATE' not in worker.upper()
assert '_copy_invoice_archive_members(files_path, bundle)' in worker
print('PASS: monotonic timer and retained elapsed')
print('PASS: long-running command heartbeat')
print('PASS: invoice archive streaming and ZIP readback')
print('PASS: JavaScript catch/finally scope regression')
print('PASS: refresh/sync order and non-destructive backup worker')
