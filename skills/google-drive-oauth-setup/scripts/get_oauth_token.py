#!/usr/bin/env python3
"""Helper local para obtener un refresh_token offline de Google Drive (OAuth 2.0 Desktop app).

Requisitos: Python 3.10+ (solo biblioteca estándar, sin dependencias externas).
Incluye PKCE (S256), validación CSRF en tiempo constante y escritura atómica segura.
Nunca imprime client_secret, códigos ni refresh_token en la consola.
"""

import argparse
import base64
import hashlib
import html
import http.server
import json
import os
import secrets
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DEFAULT_SCOPE = "https://www.googleapis.com/auth/drive"
AUTH_TIMEOUT_SECONDS = 300


def load_client_config(path: Path) -> tuple[str, str]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"No se pudo leer {path}: {exc.strerror or exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("El archivo JSON no tiene formato válido.") from exc
    if not isinstance(data, dict):
        raise ValueError("El JSON debe ser un objeto.")
    section = data.get("installed") or data.get("web")
    if not isinstance(section, dict):
        raise ValueError("El JSON no contiene una sección 'installed' ni 'web'.")
    if "web" in data and "installed" not in data:
        print(
            "Aviso: el JSON parece ser de tipo 'Web application'; se recomienda 'Desktop app'.",
            file=sys.stderr,
        )
    client_id = section.get("client_id")
    client_secret = section.get("client_secret")
    if not isinstance(client_id, str) or not isinstance(client_secret, str):
        raise ValueError("client_id o client_secret faltan o no son texto.")
    client_id = client_id.strip()
    client_secret = client_secret.strip()
    if not client_id or not client_secret:
        raise ValueError("Faltan client_id o client_secret en el archivo JSON.")
    return client_id, client_secret


def warn_if_synced_path(path: Path) -> None:
    parts = {part.lower() for part in path.resolve(strict=False).parts}
    for marker in ("onedrive", "dropbox", "google drive", "icloud drive"):
        if any(marker in part for part in parts):
            print(
                f"Aviso de seguridad: '{path}' parece estar dentro de una carpeta sincronizada ({marker}). "
                "Guarda secretos fuera de carpetas en la nube.",
                file=sys.stderr,
            )
            return


def write_env_vars(path: Path, values: dict[str, str]) -> None:
    for key, val in values.items():
        if "\r" in val or "\n" in val:
            raise ValueError(f"El valor de {key} contiene saltos de línea no permitidos.")
    if path.is_symlink():
        raise ValueError("La ruta de salida no puede ser un enlace simbólico.")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass

    existing_lines: list[str] = []
    if path.exists():
        existing_lines = path.read_text(encoding="utf-8").splitlines()
    updated_keys: set[str] = set()
    output_lines: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        candidate = stripped[7:].lstrip() if stripped.startswith("export ") else stripped
        if candidate and not candidate.startswith("#") and "=" in candidate:
            key = candidate.split("=", 1)[0].strip()
            if key in values:
                if key not in updated_keys:
                    output_lines.append(f"{key}={values[key]}")
                    updated_keys.add(key)
                continue
        output_lines.append(line)
    for key, val in values.items():
        if key not in updated_keys:
            output_lines.append(f"{key}={val}")

    content = ("\n".join(output_lines) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".drive-oauth-", dir=str(path.parent))
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def build_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Obtiene un refresh_token offline de Google Drive vía OAuth 2.0 loopback con PKCE."
    )
    parser.add_argument("--client-json", required=True, type=Path, help="Ruta al JSON OAuth Desktop app.")
    parser.add_argument("--output-env", required=True, type=Path, help="Archivo .env privado donde guardar los valores.")
    parser.add_argument("--port", default=8765, type=int, help="Puerto loopback en 127.0.0.1 (1..65535).")
    parser.add_argument("--scope", default=DEFAULT_SCOPE, help="Scope OAuth de Google Drive.")
    parser.add_argument("--no-browser", action="store_true", help="Solo imprimir la URL sin abrir navegador.")
    args = parser.parse_args()

    if not (1 <= args.port <= 65535):
        print("Error: --port debe estar entre 1 y 65535.", file=sys.stderr)
        return 1

    warn_if_synced_path(args.output_env)
    try:
        client_id, client_secret = load_client_config(args.client_json)
    except ValueError as exc:
        print(f"Error de configuración: {exc}", file=sys.stderr)
        return 1

    redirect_uri = f"http://127.0.0.1:{args.port}/"
    state = secrets.token_urlsafe(24)
    code_verifier, code_challenge = build_pkce()

    result: dict[str, str | None] = {"code": None, "error": None}

    class Handler(http.server.BaseHTTPRequestHandler):
        def _send(self, status_code: int, message: str) -> None:
            body = f"<html><body><h3>{html.escape(message)}</h3></body></html>".encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/":
                self._send(404, "No encontrado.")
                return
            params = urllib.parse.parse_qs(parsed.query)
            received_state = params.get("state", [""])[0]
            if not secrets.compare_digest(received_state, state):
                # No abortamos el servidor por peticiones accidentales (prefetch/extensiones).
                self._send(400, "Estado OAuth invalido. Ignorado.")
                return
            if "error" in params:
                result["error"] = params["error"][0]
                self._send(400, f"Autorizacion rechazada: {result['error']}")
                return
            if "code" in params and params["code"][0]:
                result["code"] = params["code"][0]
                self._send(200, "Autorizado con exito. Ya puedes cerrar esta pestana.")
                return
            self._send(400, "Falta codigo de autorizacion.")

        def log_message(self, format: str, *msg_args: object) -> None:
            return

    auth_params = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": args.scope,
            "access_type": "offline",
            "prompt": "select_account consent",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    auth_url = f"{AUTH_URL}?{auth_params}"

    deadline = time.monotonic() + AUTH_TIMEOUT_SECONDS
    with http.server.HTTPServer(("127.0.0.1", args.port), Handler) as server:
        print("Abre esta URL en el navegador con la cuenta autorizada de Google:")
        print(auth_url)
        if not args.no_browser:
            webbrowser.open(auth_url)
        while result["code"] is None and result["error"] is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print(
                    f"Error: tiempo de espera agotado ({AUTH_TIMEOUT_SECONDS}s) sin recibir autorización.",
                    file=sys.stderr,
                )
                return 1
            server.timeout = min(remaining, 5.0)
            server.handle_request()

    if result["error"] or not result["code"]:
        print(f"Error en autorización: {result['error'] or 'sin_codigo'}", file=sys.stderr)
        return 1

    payload = urllib.parse.urlencode(
        {
            "code": result["code"],
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": code_verifier,
        }
    ).encode("utf-8")
    req = urllib.request.Request(TOKEN_URL, data=payload, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            token_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_code = "unknown"
        try:
            err_body = json.loads(exc.read().decode("utf-8"))
            if isinstance(err_body, dict) and isinstance(err_body.get("error"), str):
                err_code = err_body["error"]
        except (OSError, ValueError):
            pass
        print(
            f"Error al intercambiar código por token: HTTP {exc.code} ({err_code})",
            file=sys.stderr,
        )
        return 1
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"Error de red o respuesta inválida al obtener token: {exc}", file=sys.stderr)
        return 1

    refresh_token = token_data.get("refresh_token") if isinstance(token_data, dict) else None
    if not isinstance(refresh_token, str) or not refresh_token.strip():
        print(
            "Google no devolvió refresh_token. Verifica access_type=offline y prompt=consent "
            "o revoca el permiso previo de la app en myaccount.google.com/permissions e intenta de nuevo.",
            file=sys.stderr,
        )
        return 1

    try:
        write_env_vars(
            args.output_env,
            {
                "LEX_DRIVE_CLIENT_ID": client_id,
                "LEX_DRIVE_CLIENT_SECRET": client_secret,
                "LEX_DRIVE_REFRESH_TOKEN": refresh_token.strip(),
            },
        )
    except ValueError as exc:
        print(f"Error al guardar el archivo .env: {exc}", file=sys.stderr)
        return 1

    print(f"Listo. Variables guardadas (sin mostrar valores) en: {args.output_env}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
