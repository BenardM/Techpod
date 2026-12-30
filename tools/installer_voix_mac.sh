#!/bin/bash
# Programme la génération des voix tous les jours à 6 h 10 (ou au réveil du Mac si il dormait).
# À lancer une fois, depuis la racine du dépôt : bash tools/installer_voix_mac.sh
set -e
dossier="$(cd "$(dirname "$0")/.." && pwd)"
chmod +x "$dossier/tools/voix_mac.sh"
plist="$HOME/Library/LaunchAgents/fr.techpod.voix.plist"
cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>fr.techpod.voix</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$dossier/tools/voix_mac.sh</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>6</integer><key>Minute</key><integer>10</integer></dict>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/techpod-voix.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/techpod-voix.log</string>
</dict></plist>
PLIST
launchctl unload "$plist" 2>/dev/null || true
launchctl load "$plist"
echo "Programmé : tous les jours à 6 h 10. Journal : ~/Library/Logs/techpod-voix.log"
echo "Test immédiat : launchctl start fr.techpod.voix"
