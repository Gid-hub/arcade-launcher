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

mkdir -p /etc/plymouth
cat > /etc/plymouth/plymouthd.conf << 'EOF'
[Daemon]
Theme=hiscore
ShowDelay=0
EOF

echo "Aktiverar Plymouth-temat 'hiscore' (ShowDelay=0)..."
plymouth-set-default-theme -R hiscore

# Unmask plymouth-quit services (in case an earlier run masked them) and use
# no-op drop-ins so systemd finishes boot without waiting, while plymouthd stays
# on screen until arcade-launcher takes over DRM.
PLYMOUTH_BIN="$(command -v plymouth || true)"
if command -v systemctl >/dev/null 2>&1; then
  systemctl unmask plymouth-quit.service plymouth-quit-wait.service >/dev/null 2>&1 || true
  rm -f /etc/systemd/system/plymouth-quit.service.d/retain.conf

  mkdir -p /etc/systemd/system/plymouth-quit.service.d /etc/systemd/system/plymouth-quit-wait.service.d
  cat > /etc/systemd/system/plymouth-quit.service.d/keep-until-launcher.conf << 'EOF'
[Service]
ExecStart=
ExecStart=/bin/true
EOF
  cat > /etc/systemd/system/plymouth-quit-wait.service.d/keep-until-launcher.conf << 'EOF'
[Service]
ExecStart=
ExecStart=/bin/true
EOF

  # Prevent getty@tty1 from clearing the retained splash image before .bash_profile starts
  mkdir -p /etc/systemd/system/getty@tty1.service.d
  cat > /etc/systemd/system/getty@tty1.service.d/noclear.conf << 'EOF'
[Service]
TTYVTDisallocate=no
EOF

  AUTOLOGIN_CONF="/etc/systemd/system/getty@tty1.service.d/autologin.conf"
  if [ -f "${AUTOLOGIN_CONF}" ] && grep -q 'agetty' "${AUTOLOGIN_CONF}" && ! grep -q -- '--noclear' "${AUTOLOGIN_CONF}"; then
    if [ ! -f "${AUTOLOGIN_CONF}.bak" ]; then
      cp "${AUTOLOGIN_CONF}" "${AUTOLOGIN_CONF}.bak"
    fi
    sed -i 's/\(agetty\)[[:space:]]/\1 --noclear /' "${AUTOLOGIN_CONF}"
  fi

  systemctl daemon-reload
fi

# Allow non-root launcher to run `plymouth quit` cleanly via sudo
if [ -d /etc/sudoers.d ]; then
  TMP_SUDOERS="$(mktemp)"
  cat > "${TMP_SUDOERS}" << 'EOF'
ALL ALL=(root) NOPASSWD: /usr/bin/plymouth quit, /usr/bin/plymouth quit --retain-splash, /bin/plymouth quit, /bin/plymouth quit --retain-splash
EOF
  if command -v visudo >/dev/null 2>&1; then
    if visudo -cf "${TMP_SUDOERS}" >/dev/null 2>&1; then
      install -m 0440 "${TMP_SUDOERS}" /etc/sudoers.d/arcade-plymouth
    else
      echo "Varning: visudo-validering misslyckades för /etc/sudoers.d/arcade-plymouth" >&2
    fi
  else
    install -m 0440 "${TMP_SUDOERS}" /etc/sudoers.d/arcade-plymouth
  fi
  rm -f "${TMP_SUDOERS}"
fi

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
  # Redirect tty1 kernel console output to tty3 while preserving serial0 if present
  LINE="${LINE//console=tty1/console=tty3}"

  for TOKEN in quiet splash plymouth.enable=1 plymouth.ignore-serial-consoles loglevel=0 rd.systemd.show_status=false systemd.show_status=false rd.udev.log_level=3 logo.nologo vt.global_cursor_default=0; do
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
    if ! grep -q '^boot_delay=' "${CONFIG}"; then
      printf 'boot_delay=0\n' >> "${CONFIG}"
    else
      sed -i 's/^boot_delay=.*/boot_delay=0/' "${CONFIG}"
    fi
  fi
fi

echo "Klart! Starta om Raspberry Pi för att se den nya boot-splashen direkt: sudo reboot"
