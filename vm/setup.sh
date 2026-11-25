#!/usr/bin/env bash
# Linux VM (Ubuntu 24.04 LTS) uzstādīšana banku likmju skrāpēšanai.
# Nav atkarīgs no mākoņa: izstrādē Google Cloud, ieviešanā Azure.
#
# Palaišana no nokopētās programmas mapes (sk. instrukciju):
#   sudo bash vm/setup.sh --posit-key "ssh-ed25519 AAAA... posit"
# Skriptu var palaist atkārtoti: tas atjaunina kopīgos moduļus (base.py, models.py, runner/),
# bet nepārraksta VM esošos banku skriptus, config/ failus un .env.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/likmes}"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_USER="likmes"        # skrāpēšana, Git, push
POSIT_USER="posit"       # savienojums no Posit lietotnes
EDIT_GROUP="likmes-edit" # drīkst rakstīt scrapers/ un config/
COMMON_MODULES="__init__.py base.py models.py _veidne.py"
POSIT_KEY=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --posit-key) POSIT_KEY="$2"; shift 2 ;;
        *) echo "Nezināms arguments: $1" >&2; exit 2 ;;
    esac
done

step() { echo; echo "==> $*"; }
as_run_user() { sudo -u "$RUN_USER" -H "$@"; }

[[ $EUID -eq 0 ]] || { echo "Palaid ar sudo" >&2; exit 1; }
[[ -f "$SRC/runner/run_all.py" && -f "$SRC/scrapers/base.py" ]] || { echo "Nav atrasts programmas kods mapē $SRC" >&2; exit 1; }
cd /   # lietotājs likmes netiek administratora mājas mapē, no kuras skriptu palaiž

step "Laika josla Europe/Riga un sistēmas pakotnes"
timedatectl set-timezone Europe/Riga
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3 python3-venv python3-pip git acl util-linux openssh-server sudo cron
# cron laika joslu nolasa tikai startējot
systemctl enable -q cron
systemctl restart cron
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Vajadzīgs Python 3.11+" >&2; exit 1; }

step "Lietotāji un grupa"
getent group "$EDIT_GROUP" >/dev/null || groupadd "$EDIT_GROUP"
id "$RUN_USER" >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin "$RUN_USER"
id "$POSIT_USER" >/dev/null 2>&1 || useradd --create-home --shell /bin/bash "$POSIT_USER"
passwd -l "$POSIT_USER" >/dev/null   # tikai SSH atslēga, bez paroles
usermod -aG "$EDIT_GROUP" "$RUN_USER"
usermod -aG "$EDIT_GROUP" "$POSIT_USER"
chmod 750 "/home/$RUN_USER"           # posit nedrīkst lasīt deploy key

step "Mapes un tiesības ($APP_DIR)"
install -d -o "$RUN_USER" -g "$RUN_USER" -m 755 "$APP_DIR" "$APP_DIR/runner" "$APP_DIR/data" \
    "$APP_DIR/data/vesture" "$APP_DIR/output" "$APP_DIR/logs"
for dir in scrapers config; do
    install -d -o "$RUN_USER" -g "$EDIT_GROUP" -m 2775 "$APP_DIR/$dir"
    # Jauni faili vienmēr rakstāmi grupai neatkarīgi no SFTP umask
    setfacl -R -m "g:$EDIT_GROUP:rwX" "$APP_DIR/$dir"
    setfacl -d -m "g:$EDIT_GROUP:rwX" "$APP_DIR/$dir"
done

step "Programmas kods"
install -o "$RUN_USER" -g "$RUN_USER" -m 644 "$SRC"/runner/*.py "$APP_DIR/runner/"
install -o "$RUN_USER" -g "$RUN_USER" -m 644 "$SRC/requirements.txt" "$APP_DIR/"
install -o "$RUN_USER" -g "$RUN_USER" -m 644 "$SRC/vm/vm.gitignore" "$APP_DIR/.gitignore"
for file in "$SRC"/scrapers/*.py; do
    name="$(basename "$file")"
    target="$APP_DIR/scrapers/$name"
    if [[ " $COMMON_MODULES " == *" $name "* ]]; then
        install -o "$RUN_USER" -g "$EDIT_GROUP" -m 664 "$file" "$target"
    elif [[ ! -e "$target" ]]; then  # banku skripti — tikai sākotnējā uzstādīšana
        install -o "$RUN_USER" -g "$EDIT_GROUP" -m 664 "$file" "$target"
        echo "  pievienots $name"
    fi
done
for file in "$SRC"/config/*.csv; do  # banks.csv, excel_termini.csv — tikai, ja VM to vēl nav
    name="$(basename "$file")"
    if [[ ! -e "$APP_DIR/config/$name" ]]; then
        install -o "$RUN_USER" -g "$EDIT_GROUP" -m 664 "$file" "$APP_DIR/config/$name"
        echo "  pievienots $name"
    fi
done

step "Python vide un Playwright (Chromium)"
[[ -x "$APP_DIR/venv/bin/python" ]] || as_run_user python3 -m venv "$APP_DIR/venv"
as_run_user "$APP_DIR/venv/bin/pip" install -q --upgrade pip
as_run_user "$APP_DIR/venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
"$APP_DIR/venv/bin/playwright" install-deps chromium      # sistēmas bibliotēkas (root)
as_run_user "$APP_DIR/venv/bin/playwright" install chromium

step ".env fails"
if [[ ! -e "$APP_DIR/.env" ]]; then
    install -o "$RUN_USER" -g "$RUN_USER" -m 600 "$SRC/vm/env.example" "$APP_DIR/.env"
    echo "  izveidots $APP_DIR/.env — aizpildi SMTP_* un BACKUP_REPO_URL"
fi

step "Deploy key rezerves repozitorijam"
KEY="/home/$RUN_USER/.ssh/id_ed25519"
if [[ ! -e "$KEY" ]]; then
    install -d -o "$RUN_USER" -g "$RUN_USER" -m 700 "/home/$RUN_USER/.ssh"
    as_run_user ssh-keygen -q -t ed25519 -N "" -C "likmes-vm-rezerve" -f "$KEY"
fi

step "Vietējais Git (scrapers/ un config/)"
git config --system --get-all safe.directory | grep -qx "$APP_DIR" \
    || git config --system --add safe.directory "$APP_DIR"   # lai posit var lasīt vēsturi
[[ -d "$APP_DIR/.git" ]] || as_run_user git -C "$APP_DIR" init -q -b main
# Pirmajā reizē — sākotnējais commit; atkārtoti — commit, ja setup atjaunināja kopīgos moduļus
as_run_user env APP_DIR="$APP_DIR" bash -c "cd '$APP_DIR' && venv/bin/python -m runner.git_sync commit \
    --autors 'setup.sh' --apraksts 'Uzstādīšana: kopīgie moduļi un sākotnējie skripti'"

step "Komanda likmes-cmd un sudo noteikums"
sed "s|@APP_DIR@|$APP_DIR|g" "$SRC/vm/likmes-cmd" > /usr/local/bin/likmes-cmd
chown root:root /usr/local/bin/likmes-cmd
chmod 755 /usr/local/bin/likmes-cmd
SUDOERS="/etc/sudoers.d/likmes"
echo "$POSIT_USER ALL=($RUN_USER) NOPASSWD: /usr/local/bin/likmes-cmd" > "$SUDOERS.tmp"
visudo -cf "$SUDOERS.tmp" >/dev/null || { rm -f "$SUDOERS.tmp"; echo "KĻŪDA: nederīgs sudo noteikums" >&2; exit 1; }
install -m 440 "$SUDOERS.tmp" "$SUDOERS"
rm -f "$SUDOERS.tmp"

step "SSH piekļuve"
if [[ -n "$POSIT_KEY" ]]; then
    install -d -o "$POSIT_USER" -g "$POSIT_USER" -m 700 "/home/$POSIT_USER/.ssh"
    AUTH="/home/$POSIT_USER/.ssh/authorized_keys"
    touch "$AUTH"
    grep -qxF "$POSIT_KEY" "$AUTH" || echo "$POSIT_KEY" >> "$AUTH"
    chown "$POSIT_USER:$POSIT_USER" "$AUTH"
    chmod 600 "$AUTH"
fi
ADMIN_KEYS="$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)/.ssh/authorized_keys"
# Dažos mākoņos (piem., Google OS Login) atslēgas izsniedz sshd komanda, nevis authorized_keys
KEYS_COMMAND="$(sshd -T 2>/dev/null | awk '$1 == "authorizedkeyscommand" && $2 != "none" {print $2}' || true)"
if [[ -s "$ADMIN_KEYS" || -n "$KEYS_COMMAND" ]]; then
    # Pieteikšanās tikai ar atslēgu. Pārbauda, ka administratoram atslēga ir, lai neaizslēgtu sevi
    printf '%s\n' "PasswordAuthentication no" "KbdInteractiveAuthentication no" "PermitRootLogin no" \
        > /etc/ssh/sshd_config.d/10-likmes.conf
    install -d -m 755 /run/sshd   # bez šīs mapes sshd -t ziņo kļūdu, ja ssh.service nedarbojas
    sshd -t || { rm -f /etc/ssh/sshd_config.d/10-likmes.conf; echo "KĻŪDA: nederīgi SSH iestatījumi, izmaiņa atcelta" >&2; exit 1; }
    systemctl try-reload-or-restart ssh
else
    echo "  BRĪDINĀJUMS: $ADMIN_KEYS nav atrasts — paroles pieteikšanās netika izslēgta"
fi

echo
echo "==================== Gatavs ===================="
echo "Deploy key (pievieno rezerves repozitorijam ar rakstīšanas tiesībām):"
cat "$KEY.pub"
echo
[[ -n "$POSIT_KEY" ]] || echo "Posit atslēga nav dota — palaid vēlreiz ar --posit-key \"<publiskā atslēga>\""
echo "Aizpildi $APP_DIR/.env:  sudo -u $RUN_USER nano $APP_DIR/.env"
echo "Pārbaudes palaidiens:    sudo -u $RUN_USER /usr/local/bin/likmes-cmd run"
echo
echo "Grafiks jāiestata ar roku:  sudo crontab -u $RUN_USER -e"
echo "Rinda (pirmdienās 06:00 pēc Rīgas laika):"
echo "0 6 * * 1 /usr/local/bin/likmes-cmd run >/dev/null 2>&1"
