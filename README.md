# Easynews Player 0.2.2

A VLC extension and SMPlayer launcher for authorized video files accessible through an Easynews account.

## Install on Linux

```sh
curl -fsSL https://raw.githubusercontent.com/FreesoSaiFared/easynews-player/main/bootstrap.sh | sh
~/.local/bin/easynews-player
```

Requires Python 3, venv, tar, base64, Requests 2.x (installed by the installer if needed), and VLC or SMPlayer. No root privileges are required. Configuration is preserved on upgrade.

The terminal menu lets you set the account, choose the player, test the search and launch a playlist. Option 4 starts the bridge itself when necessary. Option 3 runs the bridge in the foreground for VLC extension users. Restart VLC after installing the extension and choose View > Easynews Search.

Authentication uses EASYNEWS_USERNAME and EASYNEWS_PASSWORD. Environment values take precedence over the optional local owner-only JSON file. The file is not encrypted. Never add actual credentials to this repository.

The bridge listens on 127.0.0.1:38773; it does not expose a network listener. Keep it running for playback. Existing port users are not terminated. Only one requested search-results page is loaded. Authentication and playback depend on the upstream service and account. The login test reports upstream and accepted row counts separately.

Build a standalone installer locally with `python3 build-installer.py > bootstrap.sh`.

Version 0.2.2 contains the repaired release payload imported from the original installer, port collision handling, and search diagnostics. The original standalone bundle's history is not reproduced here.
