# ARCADE LAUNCHER (Retrowave / Synthwave)

En generell arkad-launcher i Python och Pygame för Raspberry Pi-arkadmaskin med dubbla **DragonRise "Zero Delay" USB-kontroller** (`K1–K8`), samt 6-knappars keypad och tangentbord som reserv.

## Funktioner

- **Auto-discovery (`launcher.yaml` + `game.yaml`):** Skannar konfigurerade kataloger och laddar spelmetadata, omslag, badges, kontrolltips och highscores från varje spels eget repo.
- **Retrowave / Synthwave UI:** Animerat neongrid, solnedgång vid horisonten, scanlines, karusellnavigering och auto-rullande topplistor.
- **Smidig retur:** Släpper skärm, ljud och joysticks rent innan spelet startas och återtar dem när spelet avslutas (visar kort felruta om spelet kraschar).
- **Gömd operatörsmeny:** Öppnas med hemlig knackning (`↑ ↑ ↓ ↓ ← → K1/Start`) eller `F12` / `Ctrl+O`. Visar IP-adress, CPU-temp, kör `git pull` för alla spel samt säker omstart/avstängning av Raspberry Pi.

## Installation på Raspberry Pi

```bash
# Alternativ A: Via Raspberry Pi OS apt (snabbast på Pi)
sudo apt update && sudo apt install -y python3-pygame python3-yaml

# Alternativ B: Via Python virtualenv + pip
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

chmod +x main.sh
```

## Startflaggor

| Flagga | Beskrivning |
| :--- | :--- |
| `--windowed` | Kör i fönsterläge (för utveckling/testning) och vidarebefordra `--windowed` till spel |
| `--resolution WxH` | Ange upplösning (t.ex. `1280x720`, `1024x576`, `1920x1080`) |
| `--keypad6` | Aktivera stöd för 6-knappars keypad (`2/4/5/6` styrning, `1/3` bekräfta) |
| `--config <fil>` | Ange alternativ `launcher.yaml` |

Exempel:

```bash
./main.sh
./main.sh --windowed --resolution 1280x720
```

## Autostart på Raspberry Pi

### Desktop Autologin
Skapa `~/.config/autostart/arcade-launcher.desktop`:

```ini
[Desktop Entry]
Type=Application
Name=Arcade Launcher
Exec=/bin/bash -c "sleep 2 && /home/pi/arcade-launcher/main.sh"
Path=/home/pi/arcade-launcher
Terminal=false
X-GNOME-Autostart-enabled=true
```

### Raspberry Pi OS Lite (Console Autologin)
Lägg till i `~/.bash_profile`:

```bash
if [ "$(tty)" = "/dev/tty1" ]; then
    sleep 2 && /home/pi/arcade-launcher/main.sh
fi
```

### Lösenordsfri avstängning/omstart i operatörsmenyn
Launchern provar `systemctl poweroff` / `systemctl reboot` först (fungerar normalt utan `sudo` på Raspberry Pi OS Desktop). Om din Pi ändå saknar behörighet, kör en gång:

```bash
echo "$USER ALL=(ALL) NOPASSWD: /bin/systemctl poweroff, /bin/systemctl reboot, /sbin/shutdown, /sbin/reboot" | sudo tee /etc/sudoers.d/arcade-power
```

## Kontroller

- **Arkadspak (DragonRise `K1–K8`):**
  - `← / →` eller `↑ / ↓`: Bläddra mellan spel
  - `K1` eller `K7`: Starta valt spel / Bekräfta
  - `K2`: Växla info / screenshots
  - `K3` eller `K8`: Hjälp / Tillbaka
- **6-knappars Keypad (`--keypad6`):** `2` Upp, `5` Ner, `4` Vänster, `6` Höger, `1`/`3` Starta/Bekräfta
- **Tangentbord (reserv):** Piltangenter / `WASD`, `SPACE` / `ENTER`, `I` / `TAB` (Info), `ESC` (Hjälp/Tillbaka), `F12` / `Ctrl+O` (Operatörsmeny), `Ctrl+Q` (Avsluta)

## Lägga till nya spel

Lägg en `game.yaml` i spelets rotmapp. Kopiera gärna mallen [templates/game.template.yaml](templates/game.template.yaml) som startpunkt:

```bash
cp templates/game.template.yaml ../mitt-spel/game.yaml
```

### Minimal `game.yaml` (endast `title` krävs)

Om spelet har en `main.sh` i rotmappen och en omslagsbild (`cover.png`/`.jpg` eller `assets/cover.png`/`.jpg`) räcker en enda rad:

```yaml
title: "MITT NYA SPEL"
```

Launchern använder då automatiskt `./main.sh --arcade` som startkommando och laddar omslagsbilden. Om spelet använder ett annat startkommando kan du ange `launch: "./run.sh --arcade"`. Se [../chicago/game.yaml](../chicago/game.yaml) för ett komplett exempel.

### Alla fält i `game.yaml`

| Fält | Obligatoriskt | Standardvärde | Beskrivning |
| :--- | :--- | :--- | :--- |
| `title` | **Ja** | Mappnamnet | Spelets visningsnamn i karusellen |
| `id` | Nej | Mappnamnet | Unikt internt ID |
| `tagline` | Nej | `""` | Kort underrubrik under titeln |
| `description` | Nej | `""` | Beskrivning i detaljpanelen |
| `genre` | Nej | `""` | Genre (t.ex. `Action / Arkad`) |
| `year` | Nej | `null` | Utgivningsår |
| `version` | Nej | `""` | Versionssträng (t.ex. `v1.0.0`) |
| `order` | Nej | `100` | Sorteringsvikt i karusellen (lägre = längre fram) |
| `cover` | Nej | Auto (`cover.*` / `assets/cover.*`) | Sökväg till omslagsbild; annars visas synthwave-placeholder |
| `screenshots` | Nej | `[]` | Lista med skärmdumpar (bläddras med `K2`) |
| `accent_color` | Nej | `#00F0FF` | Hex-färg för omslagsramen |
| `players.min` / `players.max` | Nej | `1` / `min` | Minsta och högsta antal spelare |
| `badges` | Nej | `<min>-<max> SPELARE` | Brickor i detaljpanelen (t.ex. `CO-OP`, `LAN`) |
| `controls` | Nej | `[]` | Lista med kontrolltips som visas i nederkant |
| `launch` | Nej | `./main.sh --arcade` (om `main.sh` finns) | Sträng eller lista med startkommando |
| `pass_display_args` | Nej | `true` | Vidarebefordra `--windowed` och `--resolution WxH` till spelet |
| `highscores.path` | Nej | `null` | Sökväg till JSON-fil med topprekord |
| `highscores.format` | Nej | `list` | `list` (`[{name, score}]`), `chicago_dual` (`{solo, coop}`) eller `json_key` |
| `highscores.key` | Nej | `scores` | Nyckel i JSON-objekt vid `format: json_key` |
| `highscores.max_entries` | Nej | `5` | Max antal rader som visas |
| `requirements.platforms` | Nej | `[]` | Tillåtna plattformar (`linux`, `windows`, `macos`) |
| `requirements.min_joysticks` | Nej | `0` | Minsta antal anslutna arkadspakar före start |
| `requirements.network` | Nej | `false` | `true` om spelet kräver lokal IP-adress |
| `requirements.commands` | Nej | `[]` | Systemkommandon som måste finnas i `PATH` |
| `requirements.python_modules` | Nej | `[]` | Python-moduler som måste vara installerade |
| `requirements.files` | Nej | `[]` | Filer (relativt spelets rot) som måste existera |
