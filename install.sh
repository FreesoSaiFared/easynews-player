#!/bin/sh
set -eu
# Local checkout or pipe a hosted, self-contained bootstrap into sh.
cd -- "$(dirname -- "$0")"
base="${XDG_DATA_HOME:-$HOME/.local/share}"
app="$base/easynews-player"
ext="$base/vlc/lua/extensions"
bin="$HOME/.local/bin"
mkdir -p "$app" "$ext" "$bin"
python3 -m venv --system-site-packages "$app/venv"
"$app/venv/bin/python" -c 'import requests; assert int(requests.__version__.split(".")[0]) == 2' 2>/dev/null || "$app/venv/bin/python" -m pip install 'requests>=2.31,<3'
install -m 644 easynews_player.py configure.py "$app/"
install -m 644 easynews.lua "$ext/"
cat > "$bin/easynews-player" <<'EOF'
#!/bin/sh
exec "${XDG_DATA_HOME:-$HOME/.local/share}/easynews-player/venv/bin/python" "${XDG_DATA_HOME:-$HOME/.local/share}/easynews-player/configure.py" "$@"
EOF
cat > "$bin/easynews-bridge" <<'EOF'
#!/bin/sh
exec "${XDG_DATA_HOME:-$HOME/.local/share}/easynews-player/venv/bin/python" "${XDG_DATA_HOME:-$HOME/.local/share}/easynews-player/configure.py" --bridge "$@"
EOF
chmod 755 "$bin/easynews-player" "$bin/easynews-bridge"
printf 'Installed. Run %s/easynews-player for the terminal configurator.\n' "$bin"
