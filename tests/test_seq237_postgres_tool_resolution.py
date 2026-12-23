from pathlib import Path
import ast, os, tempfile, shutil, subprocess, threading, time, zipfile, sys, re

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'backend/ap_invoice_purge.py').read_text(encoding='utf-8')
tree = ast.parse(source)
needed = {'_resolve_pg_tool', '_postgres_command_environment'}
funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in needed]
ns = {'Path': Path, 'os': os, 'shutil': shutil, 're': re}
exec(compile(ast.Module(body=funcs, type_ignores=[]), '<seq237 helpers>', 'exec'), ns)

# Simulate a standard Windows PostgreSQL installation with no executable on PATH.
with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    bin_dir = root / 'PostgreSQL' / '18' / 'bin'
    bin_dir.mkdir(parents=True)
    dump = bin_dir / ('pg_dump.exe' if os.name == 'nt' else 'pg_dump')
    restore = bin_dir / ('pg_restore.exe' if os.name == 'nt' else 'pg_restore')
    dump.write_text('test executable', encoding='utf-8')
    restore.write_text('test executable', encoding='utf-8')
    os.environ['ProgramFiles'] = str(root)
    os.environ.pop('PG_DUMP_PATH', None)
    os.environ.pop('PG_RESTORE_PATH', None)
    os.environ.pop('PG_BIN_PATH', None)
    # Force PATH misses so the standard Program Files fallback is exercised.
    old_path = os.environ.get('PATH', '')
    os.environ['PATH'] = ''
    try:
        resolved_dump = Path(ns['_resolve_pg_tool']('pg_dump'))
        resolved_restore = Path(ns['_resolve_pg_tool']('pg_restore', companion=resolved_dump))
        assert resolved_dump == dump.resolve(), (resolved_dump, dump)
        assert resolved_restore == restore.resolve(), (resolved_restore, restore)
        env = ns['_postgres_command_environment']({'password': 'test-secret'}, str(resolved_dump))
        assert str(bin_dir) in env['PATH'].split(os.pathsep)
        assert env['PGPASSWORD'] == 'test-secret'
    finally:
        os.environ['PATH'] = old_path
        os.environ.pop('PGPASSWORD', None)

# Static regression: every production backup/restore path now shares the resolver.
assert '_resolve_pg_tool("pg_dump")' in source
assert '_resolve_pg_tool("pg_restore", companion=pg_dump_exe)' in source
assert 'pg_restore = shutil.which("pg_restore")' not in source
assert 'shutil.which("pg_dump") or os.getenv("PG_DUMP_PATH")' not in source
worker = source.split('def _perform_invoice_backup', 1)[1].split('@app.post("/api/admin/invoice-purge/backup")', 1)[0]
assert worker.count('refresh_views()') == 2 and worker.count('sync_from_database()') == 2
assert 'DELETE FROM' not in worker.upper() and 'TRUNCATE' not in worker.upper()
print('PASS: standard Program Files pg_dump discovery without PATH')
print('PASS: pg_restore resolved beside the exact pg_dump installation')
print('PASS: PostgreSQL bin directory added to child-process PATH')
print('PASS: password passed only through PGPASSWORD environment')
print('PASS: backup worker retains refresh/sync before and after; no destructive SQL')
