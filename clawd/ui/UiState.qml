pragma Singleton
import QtQuick

// What this window remembers between starts (clawd/app.py keeps the file).
QtObject {
  property bool clawdStays: Host.stays
  onClawdStaysChanged: Host.stays = clawdStays
}
