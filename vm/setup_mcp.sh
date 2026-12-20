#!/usr/bin/env bash
# MCP serveris VM (25. funkcija): veiksmīgo Excel failu likmes MI klientiem (piem., Claude pārlūkā).
# Ieslēdz apzināti — bez šī skripta VM no interneta pieejams tikai SSH.
#
#   sudo bash vm/setup_mcp.sh <nosaukums>    # ieslēgt, piem. 34-1-2-3.sslip.io (VM publiskā IP ar defisēm)
#   sudo bash vm/setup_mcp.sh                # atjaunināt kodu (to dara arī setup.sh, ja MCP ieslēgts)
#   sudo bash vm/setup_mcp.sh --new-token    # jauns slepenais žetons (vecā adrese vairs nedarbojas)
#   sudo bash vm/setup_mcp.sh --off          # izslēgt
#
# Drošība (kāpēc tā): claude.ai savienojas no Anthropic serveriem, tāpēc MCP serverim jābūt sasniedzamam
# no interneta pa HTTPS (ports 443). Lai to kompensētu:
#   - serveris darbojas kā atsevišķs lietotājs likmes-mcp bez čaulas, ar systemd ierobežojumiem,
#     un var lasīt tikai output/ (Excel failus) un programmas kodu; .env, data/, .git, logs/ — nepieejami;
#   - rīki tikai lasa (nav failu ceļu, komandu, rakstīšanas); serveris klausās tikai 127.0.0.1:8765;
#   - HTTPS nodrošina Caddy (Let's Encrypt sertifikāts, TLS-ALPN pārbaude — ports 80 nav vajadzīgs);
#   - adresē ir slepens žetons (≥ 32 zīmes); bez tā — 404; žetons netiek rakstīts žurnālos.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/likmes}"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MCP_USER="likmes-mcp"
ENV_FILE="/etc/likmes-mcp.env"
UNIT="/etc/systemd/system/likmes-mcp.service"
PORT=8765
HOST="" NEW_TOKEN=0 OFF=0

case "${1:-}" in
    --off) OFF=1 ;;
    --new-token) NEW_TOKEN=1 ;;
    "") ;;
    -*) echo "Nezināms arguments: $1" >&2; exit 2 ;;
    *) HOST="$1" ;;
esac
step() { echo; echo "==> $*"; }
[[ $EUID -eq 0 ]] || { echo "Palaid ar sudo" >&2; exit 1; }

if [[ $OFF -eq 1 ]]; then
    systemctl disable --now likmes-mcp 2>/dev/null || true
    systemctl disable --now caddy 2>/dev/null || true
    rm -f "$UNIT" "$ENV_FILE"
    systemctl daemon-reload
    echo "MCP serveris izslēgts. Aizver portu 443 mākoņa ugunsmūrī (Google: firewall rule, Azure: NSG)."
    exit 0
fi

# Nosaukums un žetons: no argumenta vai no iepriekšējās ieslēgšanas
OLD_HOST="" OLD_TOKEN=""
if [[ -f "$ENV_FILE" ]]; then
    OLD_HOST="$(sed -n 's/^MCP_HOST=//p' "$ENV_FILE")"
    OLD_TOKEN="$(sed -n 's/^MCP_TOKEN=//p' "$ENV_FILE")"
fi
HOST="${HOST:-$OLD_HOST}"
[[ -n "$HOST" ]] || { echo "Norādi nosaukumu, piem.: sudo bash vm/setup_mcp.sh 34-1-2-3.sslip.io" >&2; exit 2; }
[[ "$HOST" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] \
    || { echo "Nederīgs nosaukums: $HOST" >&2; exit 2; }
[[ -x "$APP_DIR/venv/bin/python" ]] && "$APP_DIR/venv/bin/python" -c "import mcp" 2>/dev/null \
    || { echo "Vispirms palaid sudo bash vm/setup.sh (instalē Python pakotnes, arī mcp)" >&2; exit 1; }
TOKEN="$OLD_TOKEN"
if [[ -z "$TOKEN" || $NEW_TOKEN -eq 1 ]]; then
    TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
fi

step "Lietotājs $MCP_USER (tikai lasīšana)"
id "$MCP_USER" >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin "$MCP_USER"
# Excel failus raksta likmes; jaunie faili output/ arī būs lasāmi MCP lietotājam
setfacl -m "u:$MCP_USER:rX" "$APP_DIR/output"
setfacl -R -m "u:$MCP_USER:rX" "$APP_DIR/output"
setfacl -d -m "u:$MCP_USER:rX" "$APP_DIR/output"

step "Servera kods ($APP_DIR/mcp_server, nemaināms citiem lietotājiem)"
install -d -o root -g root -m 755 "$APP_DIR/mcp_server"
install -o root -g root -m 644 "$SRC/mcp_server/server.py" \
    "$SRC/app/excel_data.py" "$SRC/app/anomalies.py" "$SRC/app/bank_rows.py" "$APP_DIR/mcp_server/"

step "Iestatījumi $ENV_FILE (tikai root)"
umask 077
printf 'MCP_HOST=%s\nMCP_TOKEN=%s\nAPP_DIR=%s\n' "$HOST" "$TOKEN" "$APP_DIR" > "$ENV_FILE"
chmod 600 "$ENV_FILE"
umask 022

step "systemd serviss likmes-mcp"
cat > "$UNIT" <<EOF
[Unit]
Description=Banku likmju MCP serveris (tikai lasīšana)
After=network-online.target

[Service]
User=$MCP_USER
Group=$MCP_USER
EnvironmentFile=$ENV_FILE
Environment=PYTHONPATH=$APP_DIR PYTHONDONTWRITEBYTECODE=1
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/venv/bin/python $APP_DIR/mcp_server/server.py
Restart=on-failure
RestartSec=5
NoNewPrivileges=yes
CapabilityBoundingSet=
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
InaccessiblePaths=-$APP_DIR/.env -$APP_DIR/data -$APP_DIR/.git -$APP_DIR/logs
MemoryMax=600M

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable -q likmes-mcp
systemctl restart likmes-mcp

step "Caddy (HTTPS, ports 443)"
if ! command -v caddy >/dev/null; then
    # Oficiālā Caddy krātuve (Ubuntu versija ir veca)
    apt-get install -y -q debian-keyring debian-archive-keyring apt-transport-https curl gnupg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
        | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -q
    apt-get install -y -q caddy
fi
# Ports 80 netiek lietots: sertifikātu iegūst ar TLS-ALPN pārbaudi tieši portā 443; piekļuves žurnāla nav
cat > /etc/caddy/Caddyfile <<EOF
{
	auto_https disable_redirects
}

$HOST {
	tls {
		issuer acme {
			disable_http_challenge
		}
	}
	reverse_proxy 127.0.0.1:$PORT
}
EOF
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null
systemctl enable -q caddy
systemctl reload-or-restart caddy

sleep 3
systemctl is-active -q likmes-mcp || { echo "KĻŪDA: likmes-mcp nedarbojas: journalctl -u likmes-mcp" >&2; exit 1; }

echo
echo "==================== MCP gatavs ===================="
echo "1. Mākoņa ugunsmūrī atver TCP 443 (tikai šo portu), piem. Google Cloud:"
echo "   gcloud compute firewall-rules create likmes-mcp-https --allow=tcp:443 --target-tags=likmes-mcp"
echo "   gcloud compute instances add-tags <VM nosaukums> --tags=likmes-mcp --zone=<zona>"
echo "   Azure: tīkla drošības grupā (NSG) ienākošais noteikums TCP 443."
echo "2. Pārbaude (pēc ~1 min, kad Caddy ieguvis sertifikātu): curl -s -o /dev/null -w '%{http_code}\n' https://$HOST/"
echo "   Gaidāmā atbilde: 404 (bez žetona nekas nav pieejams)."
echo "3. Claude pārlūkā: Iestatījumi → Savienotāji (Connectors) → Pievienot pielāgotu savienotāju, adrese:"
echo "   https://$HOST/$TOKEN/mcp"
echo "   Adrese ir slepena (kā parole). Ja tā nonāk svešās rokās: sudo bash vm/setup_mcp.sh --new-token"
