#!/usr/bin/env bash
set -euo pipefail

if [ "${EUID}" -ne 0 ]; then
  echo "Kör skriptet med sudo: sudo $0" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
SPLASH_SRC="${REPO_DIR}/assets/boot_splash.png"

if [ ! -f "${SPLASH_SRC}" ]; then
  echo "Hittade inte ${SPLASH_SRC}" >&2
  exit 1
fi

if ! command -v plymouth-set-default-theme >/dev/null 2>&1; then
  echo "Installerar plymouth och plymouth-themes..."
  apt-get update
  apt-get install -y plymouth plymouth-themes
fi

THEME_DIR="/usr/share/plymouth/themes/hiscore"
mkdir -p "${THEME_DIR}"
cp "${SPLASH_SRC}" "${THEME_DIR}/splash.png"

cat > "${THEME_DIR}/hiscore.plymouth" << 'EOF'
[Plymouth Theme]
Name=HiSCORE
Description=HiSCORE Retrowave Arcade Boot Splash
ModuleName=script

[script]
ImageDir=/usr/share/plymouth/themes/hiscore
ScriptFile=/usr/share/plymouth/themes/hiscore/hiscore.script
EOF

cat > "${THEME_DIR}/hiscore.script" << 'EOF'
Window.SetBackgroundTopColor(0.0, 0.0, 0.0);
Window.SetBackgroundBottomColor(0.0, 0.0, 0.0);

screen_w = Window.GetWidth();
screen_h = Window.GetHeight();

orig_image = Image("splash.png");
scaled_image = orig_image.Scale(screen_w, screen_h);
sprite = Sprite(scaled_image);
sprite.SetX(0);
sprite.SetY(0);
sprite.SetZ(10);
EOF

echo "Aktiverar Plymouth-temat 'hiscore'..."
plymouth-set-default-theme -R hiscore

if [ -d /boot/firmware ] && [ -f /boot/firmware/cmdline.txt ]; then
  BOOT_DIR="/boot/firmware"
elif [ -f /boot/cmdline.txt ]; then
  BOOT_DIR="/boot"
else
  echo "Varning: hittade inte /boot/firmware/cmdline.txt eller /boot/cmdline.txt" >&2
  BOOT_DIR=""
fi

if [ -n "${BOOT_DIR}" ]; then
  CMDLINE="${BOOT_DIR}/cmdline.txt"
  CONFIG="${BOOT_DIR}/config.txt"

  if [ ! -f "${CMDLINE}.bak" ]; then
    cp "${CMDLINE}" "${CMDLINE}.bak"
  fi

  LINE="$(tr -d '\n' < "${CMDLINE}")"
  for TOKEN in quiet splash plymouth.ignore-serial-consoles logo.nologo vt.global_cursor_default=0; do
    if [[ " ${LINE} " != *" ${TOKEN} "* ]]; then
      LINE="${LINE} ${TOKEN}"
    fi
  done
  printf '%s\n' "${LINE}" > "${CMDLINE}"

  if [ -f "${CONFIG}" ]; then
    if [ ! -f "${CONFIG}.bak" ]; then
      cp "${CONFIG}" "${CONFIG}.bak"
    fi
    if ! grep -q '^disable_splash=' "${CONFIG}"; then
      printf '\ndisable_splash=1\n' >> "${CONFIG}"
    else
      sed -i 's/^disable_splash=.*/disable_splash=1/' "${CONFIG}"
    fi
  fi
fi

echo "Klart! Starta om Raspberry Pi för att se den nya boot-splashen: sudo reboot"
