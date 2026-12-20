"""Saziņa ar VM caur SSH/SFTP (paramiko).

Iestatījumi vides mainīgajos (lokāli .env, Posit Connect — Vars/secrets):
    VM_HOST, VM_USER, VM_APP_DIR, VM_SSH_KEY, VM_HOST_KEY (VM servera publiskā atslēga), [VM_PORT]
VM_SSH_KEY var būt ceļš uz atslēgas failu (ērti lokāli) vai pati atslēga
(teksts, teksts ar \\n vai base64 — Posit slepenajos mainīgajos).
"""
import base64
import io
import logging
import os
import shlex
import tarfile
import threading
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import paramiko

log = logging.getLogger(__name__)

# Uz VM drīkst rakstīt tikai šajās mapēs (to nodrošina arī VM tiesības)
WRITABLE = ("scrapers/", "config/", "runner/")
LIKMES_CMD = ["sudo", "-n", "-u", "likmes", "/usr/local/bin/likmes-cmd"]


class VMError(Exception):
    """VM nav sasniedzama vai komanda neizdevās — teksts lietotājam."""


@dataclass
class CmdResult:
    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0


def secret_key_text(value: str) -> str:
    """Atslēgas teksts no faila ceļa, PEM teksta (arī ar \\n) vai base64."""
    value = (value or "").strip()
    if not value:
        raise VMError("SSH atslēga nav iestatīta")
    try:  # Linux garam nosaukumam met OSError („File name too long”) — tad tas nav ceļš
        is_file = "BEGIN" not in value and len(value) < 260 and Path(value).expanduser().is_file()
    except OSError:
        is_file = False
    if is_file:
        return Path(value).expanduser().read_text(encoding="utf-8")
    if "BEGIN" in value:
        return value.replace("\\n", "\n") + "\n"
    if "\\" in value or value.startswith(("~", ".")) or value.count("/") > 1:  # izskatās pēc ceļa
        raise VMError(f"SSH atslēgas fails nav atrasts: {value}")
    try:
        return base64.b64decode(value).decode("utf-8")
    except ValueError as e:
        raise VMError("SSH atslēga nav ne fails, ne PEM teksts, ne base64") from e


def _load_pkey(text: str) -> paramiko.PKey:
    for cls in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
        try:
            return cls.from_private_key(io.StringIO(text))
        except paramiko.SSHException:
            continue
    raise VMError("SSH atslēgu nevar nolasīt (atbalstīti ed25519, ecdsa, rsa bez paroles)")


class VMClient:
    """Viens savienojums ar VM visai lietotnei; pieprasījumi pa vienam (slēdzene)."""

    def __init__(self, host: str, user: str, key: str, app_dir: str,
                 port: int = 22, host_key: str = "") -> None:
        self.host, self.user, self.port = host, user, port
        self.app_dir = PurePosixPath(app_dir)
        self._key, self._host_key = key, host_key
        self._ssh: paramiko.SSHClient | None = None
        self._sftp: paramiko.SFTPClient | None = None
        self._lock = threading.RLock()

    @classmethod
    def from_env(cls) -> "VMClient":
        # VM_HOST_KEY obligāts: bez tā nevar pārliecināties, ka savienojums ir ar īsto VM (MITM)
        missing = [n for n in ("VM_HOST", "VM_USER", "VM_SSH_KEY", "VM_APP_DIR", "VM_HOST_KEY")
                   if not os.getenv(n, "").strip()]
        if missing:
            raise VMError(f"Nav iestatīti vides mainīgie: {', '.join(missing)}")
        return cls(os.environ["VM_HOST"], os.environ["VM_USER"], os.environ["VM_SSH_KEY"],
                   os.environ["VM_APP_DIR"], int(os.getenv("VM_PORT") or 22), os.environ["VM_HOST_KEY"])

    # ---------- Savienojums ----------

    def _connect(self) -> paramiko.SSHClient:
        if self._ssh and self._ssh.get_transport() and self._ssh.get_transport().is_active():
            return self._ssh
        ssh = paramiko.SSHClient()
        try:  # piesprausta VM atslēga: citu serveri nepieņem
            key_type, key_b64 = self._host_key.split()[:2]
            key = paramiko.PKey.from_type_string(key_type, base64.b64decode(key_b64))
        except (ValueError, IndexError, paramiko.SSHException) as e:
            raise VMError("VM_HOST_KEY nav pareizā formātā — vajag „ssh-ed25519 AAAA…” "
                          "(VM komanda: cat /etc/ssh/ssh_host_ed25519_key.pub)") from e
        ssh.get_host_keys().add(f"[{self.host}]:{self.port}" if self.port != 22 else self.host, key_type, key)
        ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
        try:
            ssh.connect(self.host, port=self.port, username=self.user,
                        pkey=_load_pkey(secret_key_text(self._key)),
                        timeout=15, allow_agent=False, look_for_keys=False)
        except (OSError, paramiko.SSHException) as e:
            raise VMError(f"Nevar pieslēgties VM {self.user}@{self.host}: {e}") from e
        self._ssh, self._sftp = ssh, None
        return ssh

    def _sftp_client(self) -> paramiko.SFTPClient:
        if self._sftp is None or self._sftp.sock.closed:
            self._sftp = self._connect().open_sftp()
        return self._sftp

    def close(self) -> None:
        with self._lock:
            if self._ssh:
                self._ssh.close()
            self._ssh = self._sftp = None

    def _path(self, rel: str) -> str:
        p = PurePosixPath(rel)
        if p.is_absolute() or ".." in p.parts:
            raise VMError(f"Nederīgs ceļš: {rel}")
        return str(self.app_dir / p)

    # ---------- Komandas ----------

    def run(self, argv: list[str], timeout: int = 120, input: str | None = None) -> CmdResult:
        """Izpilda komandu VM mapē VM_APP_DIR un gaida rezultātu; input — teksts komandas stdin."""
        command = f"cd {shlex.quote(str(self.app_dir))} && {shlex.join(argv)}"
        with self._lock:
            try:
                stdin, stdout, stderr = self._connect().exec_command(command, timeout=timeout)
                if input is not None:
                    stdin.write(input.encode("utf-8"))
                    stdin.channel.shutdown_write()  # komanda redz stdin beigas
                out = stdout.read().decode("utf-8", "replace")
                err = stderr.read().decode("utf-8", "replace")
                # out netiek apgriezts: `git show` faila saturam jāpaliek precīzi tādam pašam
                return CmdResult(stdout.channel.recv_exit_status(), out, err.strip())
            except (OSError, paramiko.SSHException) as e:
                self.close()
                raise VMError(f"Komanda VM neizdevās: {e}") from e

    def start(self, argv: list[str]) -> None:
        """Palaiž komandu fonā (piem., skrāpēšanu), negaidot tās beigas."""
        command = f"setsid nohup {shlex.join(argv)} >/dev/null 2>&1 &"
        with self._lock:
            try:
                _, stdout, _ = self._connect().exec_command(
                    f"cd {shlex.quote(str(self.app_dir))} && {command}", timeout=30)
                stdout.channel.recv_exit_status()  # čaula beidzas uzreiz, process turpina fonā
            except (OSError, paramiko.SSHException) as e:
                self.close()
                raise VMError(f"Neizdevās palaist komandu VM: {e}") from e

    def likmes_cmd(self, *args: str, timeout: int = 120, input: str | None = None) -> CmdResult:
        return self.run([*LIKMES_CMD, *args], timeout=timeout, input=input)

    # ---------- Faili (ceļi relatīvi pret VM_APP_DIR) ----------

    def read_bytes(self, rel: str) -> bytes:
        with self._lock:
            try:
                with self._sftp_client().open(self._path(rel), "rb") as f:
                    return f.read()
            except FileNotFoundError:
                raise
            except (OSError, paramiko.SSHException) as e:
                self.close()
                raise VMError(f"Neizdevās nolasīt {rel}: {e}") from e

    def read_text(self, rel: str) -> str:
        return self.read_bytes(rel).decode("utf-8-sig")

    def read_many(self, rels: list[str], timeout: int = 120) -> dict[str, bytes]:
        """Vairāki faili vienā SSH komandā (tar) — daudz ātrāk nekā katrs atsevišķi caur SFTP, jo katrs SFTP
        fails prasa vairākus tīkla apmaiņas soļus. Neesošie faili rezultātā netiek iekļauti."""
        if not rels:
            return {}
        paths = [str(PurePosixPath(self._path(r)).relative_to(self.app_dir)) for r in rels]
        command = (f"cd {shlex.quote(str(self.app_dir))} && "
                   f"tar -cf - --ignore-failed-read -- {shlex.join(paths)} 2>/dev/null; true")
        with self._lock:
            try:
                _, stdout, _ = self._connect().exec_command(command, timeout=timeout)
                data = stdout.read()
                stdout.channel.recv_exit_status()
            except (OSError, paramiko.SSHException) as e:
                self.close()
                raise VMError(f"Neizdevās nolasīt failus no VM: {e}") from e
        found = {}
        try:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
                for member in tar:
                    f = tar.extractfile(member) if member.isfile() else None
                    if f is not None:
                        found[member.name] = f.read()
        except tarfile.TarError as e:
            raise VMError(f"Neizdevās nolasīt failus no VM: {e}") from e
        return {rel: found[p] for rel, p in zip(rels, paths) if p in found}

    def listdir(self, rel: str) -> list[str]:
        with self._lock:
            try:
                return sorted(self._sftp_client().listdir(self._path(rel)))
            except FileNotFoundError:
                return []
            except (OSError, paramiko.SSHException) as e:
                self.close()
                raise VMError(f"Neizdevās nolasīt mapi {rel}: {e}") from e

    def write_bytes(self, rel: str, data: bytes) -> None:
        """Raksta pa pagaidu failu un tad pārsauc, lai skrāpēšana neredz pusē uzrakstītu failu."""
        if not rel.startswith(WRITABLE):
            raise VMError(f"Uz VM drīkst rakstīt tikai {', '.join(WRITABLE)}: {rel}")
        target = self._path(rel)
        tmp = f"{target}.augsupiel"
        with self._lock:
            try:
                sftp = self._sftp_client()
                with sftp.open(tmp, "wb") as f:
                    f.write(data)
                sftp.posix_rename(tmp, target)
            except (OSError, paramiko.SSHException) as e:
                self.close()
                raise VMError(f"Neizdevās nosūtīt {rel} uz VM: {e}") from e

    def write_text(self, rel: str, text: str) -> None:
        self.write_bytes(rel, text.encode("utf-8"))

    def remove(self, rel: str) -> None:
        """Dzēš failu (tikai rakstāmajās mapēs); vēsturē tas paliek VM Git."""
        if not rel.startswith(WRITABLE):
            raise VMError(f"VM drīkst dzēst tikai {', '.join(WRITABLE)}: {rel}")
        with self._lock:
            try:
                self._sftp_client().remove(self._path(rel))
            except FileNotFoundError:
                raise
            except (OSError, paramiko.SSHException) as e:
                self.close()
                raise VMError(f"Neizdevās dzēst {rel} VM: {e}") from e
