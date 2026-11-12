#!/usr/bin/env bash
# One-time install of NOVA's root helper. Run:  sudo ./helper/install.sh
# Installs a ROOT-OWNED copy, so a user-writable file can never be run as root.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo:  sudo $0"; exit 1; }
here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
install -d -o root -g root -m 0755 /usr/lib/nova
install -o root -g root -m 0755 "$here/nova-helper" /usr/lib/nova/nova-helper
install -o root -g root -m 0644 "$here/io.nova.helper.policy" /usr/share/polkit-1/actions/io.nova.helper.policy
echo "Installed /usr/lib/nova/nova-helper and its polkit policy."
echo "After editing helper/nova-helper, re-run this script to update the installed copy."
