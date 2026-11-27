#!/usr/bin/env python3
"""Terminal control panel. Configuration is JSON, never executable shell code."""
import getpass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import socket

CONFIG = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config')) / 'easynews-player' / 'config.json'
APP = Path(__file__).resolve().with_name('easynews_player.py')
KEYS = ('EASYNEWS_USERNAME', 'EASYNEWS_PASSWORD')


def load():
    try:
        data = json.loads(CONFIG.read_text())
        if not isinstance(data, dict):
            raise ValueError('Configuration must be a JSON object.')
        return data
    except FileNotFoundError:
        return {}


def save(data):
    CONFIG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=CONFIG.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream, indent=2)
        os.replace(name, CONFIG)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def environment(data):
    env = os.environ.copy()
    for key in KEYS:
        if not env.get(key) and data.get(key):
            env[key] = data[key]
    return env


def healthy():
    try:
        with urllib.request.urlopen('http://127.0.0.1:38773/health', timeout=1) as response:
            return response.read() == b'Easynews Player ready'
    except OSError:
        return False


def bridge_status():
    if healthy():
        return 'running'
    try:
        with socket.create_connection(('127.0.0.1', 38773), timeout=0.5):
            return 'port occupied by another service'
    except OSError:
        return 'stopped'


def main():
    data = load()
    if len(sys.argv) > 1:
        if sys.argv[1] == "--bridge":
            os.execve(sys.executable, [sys.executable, str(APP), *sys.argv[2:]], environment(data))
        os.execve(sys.executable, [sys.executable, str(APP), *sys.argv[1:]], environment(data))
    if not sys.stdin.isatty():
        sys.exit('Run easynews-player in a terminal, or pass --help / --player / a search.')
    while True:
        env = environment(data)
        player = data.get('player', 'vlc')
        print('\n╭── Easynews Player 0.2.2 ───────────────────╮')
        print(f'│ Credentials: {"available" if all(env.get(k) for k in KEYS) else "missing"}  |  Player: {player}')
        print(f'│ Bridge: {bridge_status()}')
        print('╰────────────────────────────────────────────╯')
        print('  1  Enter account credentials\n  2  Choose VLC or SMPlayer\n  3  Start bridge (foreground)\n  4  Search and play\n  5  Forget stored credentials\n  6  Test login / search\n  q  Quit')
        try:
            option = input('Select: ').strip().lower()
            if option == '1':
                user = input('Username: ').strip()
                pwd = getpass.getpass('Password: ')
                if user and pwd:
                    if input('Store in local owner-only JSON file? [y/N] ').lower() == 'y':
                        data.update(zip(KEYS, (user, pwd))); save(data)
                    else:
                        os.environ.update(zip(KEYS, (user, pwd)))
                    print('Credentials set. Existing environment variables take precedence.')
            elif option == '2':
                choice = input('Player [vlc/smplayer]: ').strip().lower()
                if choice in ('vlc', 'smplayer'):
                    data['player'] = choice; save(data)
            elif option == '3':
                if healthy():
                    print('Bridge already running.'); continue
                if bridge_status() != 'stopped':
                    print('Port 38773 is occupied; cannot start bridge.'); continue
                subprocess.run([sys.executable, str(APP)], env=env)
            elif option == '4':
                query = input('Keywords or advanced-search URL: ').strip()
                if not query: continue
                if not shutil.which(player):
                    print(f'{player} not installed.'); continue
                if healthy():
                    # Reuse the live bridge, without launching a second listener.
                    from urllib.parse import urlencode
                    url = 'http://127.0.0.1:38773/playlist.m3u?' + urlencode({'q': query})
                    # Fetch before launching to surface errors, keep the temporary file until player exits.
                    try:
                        with urllib.request.urlopen(url, timeout=100) as response:
                            playlist = response.read()
                        if playlist == b'#EXTM3U\n':
                            print('No playable results.'); continue
                        with tempfile.NamedTemporaryFile(suffix='.m3u8') as file:
                            file.write(playlist); file.flush()
                            subprocess.run([player, file.name], env={k:v for k,v in env.items() if k not in KEYS})
                    except OSError as exc:
                        print(f'Local bridge search failed: {type(exc).__name__}')
                else:
                    subprocess.run([sys.executable, str(APP), '--player', player, '--', query], env=env)
            elif option == '5':
                for key in KEYS:
                    data.pop(key, None); os.environ.pop(key, None)
                save(data)
                print('Stored credentials removed. Restart any running bridge to discard its credentials.')
            elif option == '6':
                from easynews_player import EasynewsClient
                import requests
                if not all(env.get(k) for k in KEYS):
                    print('Set both credentials first.'); continue
                try:
                    client = EasynewsClient(*(env[k] for k in KEYS))
                    rows = client.search('nature')
                    raw = client.last_search_stats['raw_rows']
                    print(f'Search HTTP 200: {raw} upstream rows; {len(rows)} playable video results.')
                    if not raw:
                        print('Easynews returned no rows. Try a broader keyword or a known-good search URL.')
                    elif not rows:
                        print('Easynews returned rows, but none matched the supported video schema.')
                except (ValueError, requests.RequestException) as exc:
                    print(str(exc) if isinstance(exc, ValueError) else 'Connection failed.')
            elif option in ('q', 'quit'):
                return
        except (KeyboardInterrupt, EOFError):
            print(); return

if __name__ == '__main__':
    main()
