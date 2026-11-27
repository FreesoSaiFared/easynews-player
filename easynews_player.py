#!/usr/bin/env python3
"""Local Easynews search and streaming bridge for VLC and SMPlayer."""
import argparse
import os
import re
import secrets
import shutil
import subprocess
import threading
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit

import requests

HOST = '127.0.0.1'
PORT = 38773
API = 'https://members.easynews.com/2.0/search/solr-search/advanced'
VIDEO_EXT = {'.mp4', '.mkv', '.avi', '.mov', '.m4v', '.mpg', '.mpeg', '.wmv', '.webm', '.flv', '.ts', '.m2ts', '.3gp', '.divx', '.asf', '.vob', '.ogv', '.rmvb', '.xvid', '.avc'}


def search_parameters(value):
    """Keep repeated query parameters, including group and file-type filters."""
    value = value.strip()
    if not value:
        raise ValueError('Enter an Easynews search URL or keywords.')
    if value.startswith(('https://', 'http://')):
        p = urlsplit(value)
        if p.hostname != 'members.easynews.com' or p.username or p.password or p.port not in (None, 443) or p.scheme != 'https' or p.path.rstrip('/') not in ('/2.0/index/advanced', '/2.0/search/solr-search/advanced'):
            raise ValueError('Expected an HTTPS Easynews 2.0 advanced-search URL.')
        params = parse_qsl(p.query, keep_blank_values=True, max_num_fields=300)
    else:
        params = [('gps', value), ('safeO', '1'), ('spamf', '1'), ('u', '1'), ('s1', 'dtime'), ('s1d', '-'), ('s2', 'dsize'), ('s2d', '-')]
    keys = {k for k, _ in params}
    for key, default in [('st', 'adv'), ('sb', '1'), ('pno', '1'), ('pby', '1000'), ('fty[]', 'VIDEO'), ('sS', '3')]:
        if key not in keys:
            params.append((key, default))
    return params


def trusted_url(url):
    """Credentials may only be sent to HTTPS Easynews hosts."""
    p = urlsplit(url)
    host = p.hostname or ''
    if p.scheme != 'https' or not (host == 'easynews.com' or host.endswith('.easynews.com')) or p.username or p.password or p.port not in (None, 443):
        raise ValueError('Unexpected Easynews download or redirect host.')
    return url


def path_component(value):
    value = str(value)
    if not value or value in ('.', '..'):
        raise ValueError('Invalid download path component.')
    return quote(value, safe='')


def result_items(payload):
    """Convert the observed Easynews v2 JSON schema into ordered stream items."""
    rows = payload.get('data')
    if not isinstance(rows, list):
        raise ValueError('Unexpected Easynews JSON schema: no data array.')
    if not rows:
        return []
    base = str(payload.get('downURL', ''))
    if base.startswith('//'):
        base = 'https:' + base
    elif base.startswith('http://'):
        base = 'https://' + base[len('http://'):]
    base = trusted_url(base)
    parts = urlsplit(base)
    if parts.query or parts.fragment:
        raise ValueError('Unexpected query or fragment in download base.')
    farm, port = (path_component(payload.get(k, '')) for k in ('dlFarm', 'dlPort'))
    prefix = base.rstrip('/') + '/' + farm + '/' + port
    items, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        digest = str(row.get('0') or '')
        title = str(row.get('10') or row.get('1') or '')
        ext = str(row.get('11') or row.get('2') or '')
        if ext and not ext.startswith('.'):
            ext = '.' + ext
        if not digest or not title or ext.lower() not in VIDEO_EXT or row.get('virus') is True or row.get('passwd') is True or str(row.get('type', 'VIDEO')).upper() != 'VIDEO':
            continue
        filename = title + ext
        url = prefix + '/' + path_component(digest + ext) + '/' + path_component(filename)
        if url in seen:
            continue
        seen.add(url)
        label = re.sub(r'[\x00-\x1f\x7f]', ' ', filename).strip()
        items.append((label, trusted_url(url)))
    return items


class EasynewsClient:
    def __init__(self, username, password):
        self.auth = (username, password)

    def request(self, method, url, *, headers=None, stream=False):
        # Follow redirects ourselves so authentication never escapes Easynews.
        for _ in range(6):
            response = requests.request(method, trusted_url(url), auth=self.auth,
                headers={'Accept-Encoding': 'identity', **(headers or {})},
                timeout=(10, 90), stream=stream, allow_redirects=False)
            if response.status_code not in (301, 302, 303, 307, 308):
                return response
            location = response.headers.get('Location')
            response.close()
            if not location:
                raise ValueError('Easynews redirect missing Location.')
            url = urljoin(url, location)
        raise ValueError('Too many Easynews redirects.')

    def search(self, value):
        params = search_parameters(value)
        with self.request('GET', API + '?' + urlencode(params), headers={'Accept': 'application/json'}) as response:
            if response.status_code == 401:
                raise ValueError('Easynews rejected the supplied credentials (401).')
            if response.status_code != 200:
                raise ValueError(f'Easynews search returned HTTP {response.status_code}.')
            try:
                payload = response.json()
            except ValueError:
                raise ValueError('Easynews did not return JSON; check API availability and login.') from None
        if not isinstance(payload, dict):
            raise ValueError('Unexpected Easynews JSON response.')
        items = result_items(payload)
        self.last_search_stats = {
            'raw_rows': len(payload['data']),
            'playable_rows': len(items),
        }
        return items


class Bridge(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, client):
        super().__init__(address, Handler)
        self.client = client
        self.streams = OrderedDict()
        self.lock = threading.Lock()

    @property
    def origin(self):
        return f'http://{HOST}:{self.server_port}'

    def playlist(self, value):
        items = self.client.search(value)
        result = ['#EXTM3U']
        with self.lock:
            for title, upstream in items:
                token = secrets.token_urlsafe(24)
                self.streams[token] = upstream
                result.extend([f'#EXTINF:-1,{title}', f'{self.origin}/stream/{token}'])
            while len(self.streams) > 20000:
                self.streams.popitem(last=False)
        return '\n'.join(result) + '\n'


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        # Never put search terms or stream tokens in the console logs.
        pass

    def reply(self, status, body, content_type='text/plain; charset=utf-8'):
        body = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def do_GET(self):
        self.handle_request()

    def do_HEAD(self):
        self.handle_request()

    def handle_request(self):
        # Prevent cross-origin browser requests and DNS rebinding to the local bridge.
        if self.headers.get('Host') != f'{HOST}:{self.server.server_port}' or self.headers.get('Origin') or self.headers.get('Sec-Fetch-Site') not in (None, 'none'):
            return self.reply(403, 'Local media clients only.')
        p = urlsplit(self.path)
        if p.path == '/health':
            return self.reply(200, 'Easynews Player ready')
        if p.path == '/playlist.m3u' and self.command == 'GET':
            try:
                values = dict(parse_qsl(p.query, max_num_fields=4))
                playlist = self.server.playlist(values.get('q', ''))
            except ValueError as exc:
                return self.reply(400, str(exc))
            except requests.RequestException:
                return self.reply(502, 'Easynews connection failed.')
            return self.reply(200, playlist, 'audio/x-mpegurl; charset=utf-8')
        if p.path.startswith('/stream/'):
            token = p.path.removeprefix('/stream/')
            with self.server.lock:
                upstream = self.server.streams.get(token)
            if upstream is None:
                return self.reply(404, 'Playlist expired; run the search again.')
            return self.stream(upstream)
        return self.reply(404, 'Unknown endpoint.')

    def stream(self, upstream):
        headers = {k: self.headers[k] for k in ('Range', 'If-Range') if k in self.headers}
        try:
            response = self.server.client.request(self.command, upstream, headers=headers, stream=True)
        except (ValueError, requests.RequestException):
            return self.reply(502, 'Easynews stream unavailable.')
        with response:
            if response.status_code not in (200, 206, 416):
                return self.reply(502, f'Easynews stream returned HTTP {response.status_code}.')
            if response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                return self.reply(502, 'Unexpected compressed stream response.')
            self.send_response(response.status_code)
            for key in ('Content-Type', 'Content-Length', 'Content-Range', 'Accept-Ranges', 'ETag', 'Last-Modified'):
                if key in response.headers:
                    self.send_header(key, response.headers[key])
            self.send_header('Cache-Control', 'no-store')
            if 'Content-Length' not in response.headers:
                self.send_header('Connection', 'close')
                self.close_connection = True
            self.end_headers()
            if self.command == 'HEAD':
                return
            try:
                for chunk in response.raw.stream(256 * 1024, decode_content=False):
                    if chunk:
                        self.wfile.write(chunk)
            except (OSError, requests.RequestException):
                self.close_connection = True
            except Exception:
                # Upstream disconnect after response headers: abort, never append an error body.
                self.close_connection = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('search', nargs='?', help='Advanced-search URL or keywords')
    parser.add_argument('--player', choices=['vlc', 'smplayer'], default='vlc')
    args = parser.parse_args()
    username, password = os.environ.get('EASYNEWS_USERNAME'), os.environ.get('EASYNEWS_PASSWORD')
    if not username or not password:
        parser.error('Set EASYNEWS_USERNAME and EASYNEWS_PASSWORD.')
    if args.search and not shutil.which(args.player):
        parser.error(f'{args.player} was not found on PATH.')
    client = EasynewsClient(username, password)
    try:
        listener = Bridge((HOST, PORT), client)
    except OSError as exc:
        parser.exit(1, f'Cannot bind {HOST}:{PORT}: {exc.strerror}. Check whether another bridge or service is running.\n')
    with listener as server:
        if args.search:
            # Search before launching the player, then give it a temporary local playlist.
            import tempfile
            try:
                playlist = server.playlist(args.search)
            except (ValueError, requests.RequestException) as exc:
                parser.exit(1, f'Search failed: {exc if isinstance(exc, ValueError) else "connection failed"}\n')
            if playlist == '#EXTM3U\n':
                parser.exit(1, 'No playable video results.\n')
            with tempfile.NamedTemporaryFile(mode='w', suffix='.m3u8', encoding='utf-8', delete=False) as out:
                out.write(playlist)
                playlist_file = out.name
            print(f'Loaded {(len(playlist.splitlines()) - 1) // 2} videos. Keep this bridge running.', flush=True)
            try:
                child_env = {k: v for k, v in os.environ.items() if k not in ('EASYNEWS_USERNAME', 'EASYNEWS_PASSWORD')}
                subprocess.Popen([args.player, playlist_file], env=child_env)
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                os.unlink(playlist_file)
        else:
            print(f'Easynews bridge listening on {server.origin}. Open the VLC extension.', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
