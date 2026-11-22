"""Local Docker acceptance with synthetic credentials; never loads project .env.
Run: cd backend && uv run --frozen ../scripts/verify_container.py [--keep-browser]
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client as http_client
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

from argon2 import PasswordHasher

ROOT = Path(__file__).resolve().parents[1]


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, capture_output=True, **kwargs).stdout.strip()


def unused_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--keep-browser', action='store_true')
    parser.add_argument('--image-tag', default='p4-local')
    parser.add_argument('--seed-json', type=Path, help='Synthetic export only; never use a private export')
    args = parser.parse_args()
    seed = json.loads(args.seed_json.read_text()) if args.seed_json else None
    if seed is not None:
        assert seed['format_version'] == 2 and seed['history']['records'], 'Use a v2 fixture with history'
    work = Path(tempfile.mkdtemp(prefix='anitrace-container-'))
    data = work / 'data'; data.mkdir(mode=0o700)
    password = 'synthetic-container-test-2026'
    password_file = work / 'password-hash'
    password_file.write_text(PasswordHasher().hash(password)); password_file.chmod(0o600)
    port, tls_port = unused_port(), unused_port()
    project = f'anitrace-check-{os.getpid()}'
    env = {key: value for key, value in os.environ.items() if not key.startswith('ANITRACE_')}
    env.update(ANITRACE_IMAGE_TAG=args.image_tag, ANITRACE_PUBLIC_ORIGIN=f'https://127.0.0.1:{tls_port}',
        ANITRACE_HOST_DATA_DIR=str(data), ANITRACE_PASSWORD_HASH_PATH=str(password_file),
        ANITRACE_UID=str(os.getuid()), ANITRACE_GID=str(os.getgid()), ANITRACE_AUTO_SYNC='false',
        ANITRACE_HOST_PORT=str(port), ANITRACE_ADMIN_USERNAME='admin')
    compose = ['docker', 'compose', '--env-file', '/dev/null', '-p', project, '-f', str(ROOT / 'compose.yaml')]

    def dc(*values, **kwargs):
        return run(*compose, *values, env=env, **kwargs)

    def http(path, body=None, *, headers=None, base=None, context=None, method=None):
        request = urllib.request.Request((base or f'http://127.0.0.1:{port}') + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Content-Type': 'application/json', **(headers or {})}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10, context=context) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as response:
            return response.code, response.headers, response.read()

    def ready():
        for _ in range(100):
            try:
                if http('/api/v1/health')[0] == 200: return
            except OSError: pass
            time.sleep(0.1)
        raise AssertionError('container failed readiness')

    retained = False
    proxy = None
    try:
        dc('config', '--quiet')
        dc('up', '-d', '--no-build', '--wait', '--wait-timeout', '60')
        cid = dc('ps', '-q')
        assert run('docker', 'exec', cid, 'id', '-u') == str(os.getuid())
        assert run('docker', 'inspect', '--format', '{{.HostConfig.ReadonlyRootfs}}', cid) == 'true'
        run('docker', 'exec', cid, 'python', '-c',
            "from pathlib import Path; import shutil; "
            "processes=[p for p in Path('/proc').iterdir() if p.name.isdigit()]; "
            "workers=[p for p in processes if any(Path(a.decode()).name=='uvicorn' "
            "for a in (p/'cmdline').read_bytes().split(b'\\0') if a)]; "
            "assert len(workers)==1; assert shutil.which('node') is None; assert shutil.which('uv') is None; "
            "assert not Path('app/demo.py').exists()")
        image = json.loads(run('docker', 'image', 'inspect', f'anitrace:{args.image_tag}'))[0]
        def revision():
            return dc('exec', '-T', 'anitrace', 'python', '-c',
                "import sqlite3; c=sqlite3.connect('/data/anitrace.sqlite3'); "
                "print(c.execute('SELECT version_num FROM alembic_version').fetchone()[0]); "
                "assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'; "
                "assert not c.execute('PRAGMA foreign_key_check').fetchall()")
        assert revision() == '0009_collection_updated'
        if seed is not None:
            dc('stop')
            data = work / 'seeded'; data.mkdir(mode=0o700)
            (data / 'synthetic.json').write_text(json.dumps(seed))
            env['ANITRACE_HOST_DATA_DIR'] = str(data)
            dc('run', '--rm', '--no-deps', 'anitrace', 'python', '-m', 'app.cli', 'import',
               '--input', '/data/synthetic.json', '--database', '/data/anitrace.sqlite3')
            dc('up', '-d', '--no-build', '--wait', '--wait-timeout', '60')
            cid = dc('ps', '-q')
            assert revision() == '0009_collection_updated'
        # Real loopback HTTPS proxy, synthetic self-signed certificate only.
        key, cert = work / 'test-key.pem', work / 'test-cert.pem'
        run('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(key),
            '-out', str(cert), '-subj', '/CN=localhost', '-days', '1')
        class Proxy(BaseHTTPRequestHandler):
            def log_message(self, *_args): pass
            def handle_request(self):
                upstream = http_client.HTTPConnection('127.0.0.1', port, timeout=10)
                body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
                headers = dict(self.headers)
                headers.update({'X-Forwarded-Proto': 'https', 'X-Forwarded-For': '198.51.100.25'})
                upstream.request(self.command, self.path, body=body, headers=headers)
                response = upstream.getresponse(); raw = response.read()
                self.send_response(response.status)
                for name, value in response.getheaders():
                    if name.lower() not in {'transfer-encoding', 'connection', 'content-length'}: self.send_header(name, value)
                self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
                upstream.close()
            do_GET = do_POST = do_PATCH = handle_request
        proxy = ThreadingHTTPServer(('127.0.0.1', tls_port), Proxy)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.load_cert_chain(cert, key)
        proxy.socket = tls.wrap_socket(proxy.socket, server_side=True)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        # Trust is disabled only for this freshly generated loopback test cert.
        context = ssl._create_unverified_context()
        base = env['ANITRACE_PUBLIC_ORIGIN']
        def https(path, body=None, **kwargs): return http(path, body, base=base, context=context, **kwargs)
        assert https('/api/v1/export')[0] == 401
        status, headers, raw = https('/api/v1/auth/login', {'username': 'admin', 'password': password}, headers={'Origin': base})
        assert status == 200, (status, raw)
        assert all(flag in headers['Set-Cookie'].lower() for flag in ('secure', 'httponly', 'samesite=lax'))
        cookie = headers['Set-Cookie'].split(';')[0]
        csrf = json.loads(raw)['csrf_token']
        auth = {'Cookie': cookie, 'Origin': base, 'X-CSRF-Token': csrf}
        assert https('/api/v1/preferences', {'show_ratings': True}, headers=auth, method='PATCH')[0] == 200
        assert https('/api/v1/preferences', {'show_ratings': False}, headers={'Cookie': cookie, 'Origin': 'https://evil.example'}, method='PATCH')[0] == 403
        assert https('/settings')[0] == 200
        assert https('/api/v1/not-real')[0] == 404
        assert https('/assets/missing.js')[0] == 404
        status, _, exported_raw = https('/api/v1/export', headers={'Cookie': cookie})
        assert status == 200
        exported = json.loads(exported_raw)
        assert exported['format_version'] == 2
        if seed is not None:
            for field in ('history', 'works', 'bangumi_user_id'):
                assert exported[field] == seed[field], field
        dc('restart'); ready()
        assert json.loads(https('/api/v1/preferences', headers={'Cookie': cookie})[2])['show_ratings'] is True
        restarted = json.loads(https('/api/v1/export', headers={'Cookie': cookie})[2])
        for field in ('history', 'works', 'preferences', 'bangumi_user_id'):
            assert restarted[field] == exported[field], field
        # Active DB backup and independent restore, then old cookie is rejected.
        dc('exec', '-T', 'anitrace', 'python', '-m', 'app.cli', 'backup', '--output', '/data/check.sqlite3')
        dc('exec', '-T', 'anitrace', 'python', '-m', 'app.cli', 'restore', '--input', '/data/check.sqlite3', '--database', '/data/restored.sqlite3')
        def container_log():
            result = subprocess.run(['docker', 'logs', cid], check=True, capture_output=True, text=True)
            return result.stdout + result.stderr
        previous_shutdowns = container_log().count('Application shutdown complete')
        dc('stop')
        exit_code = run('docker', 'inspect', '--format', '{{.State.ExitCode}}', cid)
        # Uvicorn re-raises SIGTERM after completing lifespan cleanup: 128+15.
        assert exit_code in {'0', '143'}, exit_code
        assert container_log().count('Application shutdown complete') == previous_shutdowns + 1
        print(f'PASS: graceful SIGTERM, new application shutdown completed; exit code {exit_code}')
        # New isolated directory, no replacement of the source database.
        restored = work / 'restored'; restored.mkdir(mode=0o700)
        (data / 'restored.sqlite3').rename(restored / 'anitrace.sqlite3')
        env['ANITRACE_HOST_DATA_DIR'] = str(restored)
        dc('up', '-d', '--no-build', '--wait', '--wait-timeout', '60')
        assert https('/api/v1/auth/session', headers={'Cookie': cookie})[0] == 401
        assert revision() == '0009_collection_updated'
        dc('exec', '-T', 'anitrace', 'python', '-m', 'app.cli', 'export', '--output', '/data/restored-export.json')
        recovered = json.loads((restored / 'restored-export.json').read_text())
        for field in ('history', 'works', 'preferences', 'bangumi_user_id'):
            assert recovered[field] == exported[field], field
        dc('stop')
        # Exercise the actual image entrypoint against a synthetic P4 database.
        old = work / 'old-p4'; old.mkdir(mode=0o700)
        env['ANITRACE_HOST_DATA_DIR'] = str(old)
        dc('run', '--rm', '--no-deps', 'anitrace', 'python', '-c',
           "from alembic import command; from app.db.session import migration_config; import sqlite3; from pathlib import Path; "
           "p=Path('/data/anitrace.sqlite3'); command.upgrade(migration_config(p),'0004_emby_media'); "
           "c=sqlite3.connect(p); c.execute(\"UPDATE instance SET mode='production'\"); "
           "c.execute('UPDATE preferences SET show_ratings=1'); c.commit()")
        dc('up', '-d', '--no-build', '--wait', '--wait-timeout', '60')
        assert revision() == '0009_collection_updated'
        with sqlite3.connect(old / 'anitrace.sqlite3') as connection:
            assert connection.execute('SELECT show_ratings FROM preferences').fetchone()[0] == 1
        backups = list((old / 'backups').glob('*.sqlite3'))
        assert len(backups) == 1
        with sqlite3.connect(backups[0]) as connection:
            assert connection.execute('SELECT version_num FROM alembic_version').fetchone()[0] == '0004_emby_media'
        assert json.loads(Path(str(backups[0]) + '.manifest.json').read_text())['database_revision'] == '0004_emby_media'
        dc('stop')
        # Unknown migration: start fails closed without Uvicorn or data loss.
        broken = work / 'broken'; broken.mkdir(mode=0o700)
        with sqlite3.connect(broken / 'anitrace.sqlite3') as connection:
            connection.execute('CREATE TABLE instance (id INTEGER PRIMARY KEY, mode TEXT)')
            connection.execute("INSERT INTO instance VALUES (1,'production')")
            connection.execute('CREATE TABLE alembic_version (version_num TEXT)')
            connection.execute("INSERT INTO alembic_version VALUES ('unknown_revision')")
        env['ANITRACE_HOST_DATA_DIR'] = str(broken)
        result = subprocess.run([*compose, 'run', '--rm', '--no-deps', 'anitrace'], env=env, capture_output=True, text=True)
        assert result.returncode != 0 and 'Uvicorn running' not in result.stdout + result.stderr
        with sqlite3.connect(broken / 'anitrace.sqlite3') as connection:
            assert connection.execute('SELECT version_num FROM alembic_version').fetchone()[0] == 'unknown_revision'
        print('PASS: non-root/read-only, single-process entry, health, SPA/API 404, HTTPS proxy/cookie/Origin, restart, backup/restore/session revocation, migration failure')
        if args.keep_browser:
            # Independently import the synthetic contract example for UI checks.
            browser_data = work / 'browser'; browser_data.mkdir(mode=0o700)
            (browser_data / 'example.json').write_bytes((ROOT / 'docs/contracts/export-v1.example.json').read_bytes())
            env['ANITRACE_HOST_DATA_DIR'] = str(browser_data)
            dc('run', '--rm', '--no-deps', 'anitrace', 'python', '-m', 'app.cli', 'import',
               '--input', '/data/example.json', '--database', '/data/anitrace.sqlite3')
            env['ANITRACE_PUBLIC_ORIGIN'] = f'http://127.0.0.1:{port}'
            override = work / 'browser.yaml'
            override.write_text('services:\n  anitrace:\n    environment:\n      ANITRACE_ENV: development\n')
            compose.extend(['-f', str(override)])
            dc('up', '-d', '--no-build', '--wait', '--wait-timeout', '60')
            retained = True
            print(f'Browser URL: http://127.0.0.1:{port}/settings ; synthetic login admin / {password}')
        (work / 'evidence.json').write_text(json.dumps({
            'project': project, 'directory': str(work), 'port': port, 'retained': retained,
            'image_id': image['Id'], 'platform': f"{image['Os']}/{image['Architecture']}",
            'image_tag': args.image_tag, 'migration': '0009_collection_updated',
            'seeded_history_records': len(seed['history']['records']) if seed else 0,
            'passed': True,
            'checks': ['fresh_init', 'non_root', 'readonly_root', 'single_worker', 'no_demo',
                       'https_cookie_origin', 'spa_api_404', 'v2_export', 'restart_persistence',
                       'graceful_shutdown', 'backup_restore_semantics', 'session_revocation',
                       'p4_upgrade_with_backup', 'migration_failure_closed'],
        }, indent=2) + '\n')
        print(f'Evidence directory: {work}')
    finally:
        if proxy: proxy.shutdown(); proxy.server_close()
        if not retained: dc('down')


if __name__ == '__main__':
    main()
