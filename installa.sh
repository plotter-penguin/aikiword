#!/bin/sh
# Installa AIKIWORD solo per l'utente corrente (niente sudo).  Per toglierlo:  sh installa.sh --rimuovi
set -e
cd "$(dirname "$0")"
ID=it.locale.Aikiword
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN="$HOME/.local/bin"
APP="$DATA/aikiword"
DESK="$DATA/applications/$ID.desktop"
ICON="$DATA/icons/hicolor/scalable/apps/$ID.svg"

aggiorna() {
    update-desktop-database -q "$DATA/applications" 2>/dev/null || true
    touch "$DATA/icons/hicolor" 2>/dev/null || true
}

if [ "$1" = "--rimuovi" ]; then
    rm -f "$APP/aikiword.py" "$BIN/aikiword" "$DESK" "$ICON"
    rm -rf "$APP/__pycache__"
    rmdir "$APP" 2>/dev/null || true
    aggiorna
    echo "AIKIWORD rimosso."
    exit 0
fi

if ! /usr/bin/python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1"); from gi.repository import Adw; Adw.WrapBox' 2>/dev/null; then
    echo "Mancano le librerie grafiche. Installale con:"
    echo "  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1"
    exit 1
fi

# Programmi predefiniti attuali: installare AIKIWORD non deve cambiarli.
TIPI="application/rtf text/rtf text/plain"
PRIMA=""
for t in $TIPI; do
    PRIMA="$PRIMA $t=$(xdg-mime query default "$t" 2>/dev/null || true)"
done

mkdir -p "$APP" "$BIN" "$(dirname "$DESK")" "$(dirname "$ICON")"
install -m 755 aikiword.py "$APP/aikiword.py"
install -m 644 aikiword.svg "$ICON"
ln -sf "$APP/aikiword.py" "$BIN/aikiword"
cat > "$DESK" <<FINE
[Desktop Entry]
Type=Application
Name=AIKIWORD
GenericName=Editor di testo
Comment=Scrivi documenti RTF e di testo, in stile WordPad
Exec="$APP/aikiword.py" %F
Icon=$ID
Terminal=false
Categories=Office;WordProcessor;GTK;
MimeType=application/rtf;text/rtf;text/plain;
Keywords=aikiword;wordpad;testo;rtf;scrivere;editor;
StartupNotify=true
FINE
aggiorna
for v in $PRIMA; do
    t="${v%%=*}"; app="${v#*=}"
    if [ -n "$app" ] && [ "$app" != "$(xdg-mime query default "$t" 2>/dev/null)" ]; then
        xdg-mime default "$app" "$t"
    fi
done
echo "Fatto: cerca «AIKIWORD» nel menu delle applicazioni."
