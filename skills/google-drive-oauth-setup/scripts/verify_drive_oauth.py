#!/usr/bin/env python3
"""Verificación segura de credenciales OAuth de Google Drive.

Requisitos: Python 3.10+ (solo biblioteca estándar, sin dependencias externas).
Nunca imprime access_token, refresh_token ni client_secret en la consola.
"""

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN_URL = "https://oauth2.googleapis.com/token"
API_BASE = "https://www.googleapis.com"
PDF_MIME = "application/pdf"
MIN_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        if s.startswith("export "):
            s = s[7:].lstrip()
        k, v = s.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def api_json(req: urllib.request.Request, timeout: int = 30) -> dict:
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data if isinstance(data, dict) else {}
    except urllib.error.HTTPError as exc:
        err_code = "unknown"
        try:
            body = json.loads(exc.read().decode("utf-8"))
            if isinstance(body, dict):
                err = body.get("error")
                if isinstance(err, str):
                    err_code = err
                elif isinstance(err, dict) and isinstance(err.get("message"), str):
                    err_code = err["message"][:160]
        except (OSError, ValueError):
            pass
        raise RuntimeError(f"HTTP {exc.code} ({err_code})") from exc


def refresh_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    payload = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")
    req = urllib.request.Request(TOKEN_URL, data=payload, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    data = api_json(req)
    token = data.get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("La respuesta de OAuth no incluyó access_token.")
    return token


def list_root(token: str, root_id: str, shared_drive_id: str | None) -> int:
    q = f"'{root_id}' in parents and trashed = false"
    params = {
        "q": q,
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
        "fields": "files(id,mimeType)",
        "pageSize": "10",
    }
    if shared_drive_id:
        params["corpora"] = "drive"
        params["driveId"] = shared_drive_id
    url = f"{API_BASE}/drive/v3/files?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, method="GET")
    req.add_header("Authorization", f"Bearer {token}")
    data = api_json(req)
    files = data.get("files")
    return len(files) if isinstance(files, list) else 0


def test_write_cycle(token: str, root_id: str) -> None:
    expected_sha = hashlib.sha256(MIN_PDF).hexdigest()
    boundary = "drive-oauth-verify-boundary"
    metadata = json.dumps({"name": "_oauth_verify_temp.pdf", "parents": [root_id]}).encode("utf-8")
    body = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
    ).encode("utf-8") + metadata + (
        f"\r\n--{boundary}\r\n"
        f"Content-Type: {PDF_MIME}\r\n\r\n"
    ).encode("utf-8") + MIN_PDF + f"\r\n--{boundary}--\r\n".encode("utf-8")

    upload_url = (
        f"{API_BASE}/upload/drive/v3/files"
        "?uploadType=multipart&supportsAllDrives=true&fields=id,size,sha256Checksum"
    )
    req = urllib.request.Request(upload_url, data=body, method="POST")
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", f"multipart/related; boundary={boundary}")
    uploaded = api_json(req)
    file_id = uploaded.get("id")
    if not isinstance(file_id, str) or not file_id:
        raise RuntimeError("La subida de prueba no devolvió file id.")
    try:
        if uploaded.get("sha256Checksum") != expected_sha:
            raise RuntimeError("SHA-256 devuelto por Drive no coincide con el PDF de prueba.")
    finally:
        del_url = f"{API_BASE}/drive/v3/files/{urllib.parse.quote(file_id)}?supportsAllDrives=true"
        del_req = urllib.request.Request(del_url, method="DELETE")
        del_req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(del_req, timeout=30):
            pass


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verifica refresh_token y permisos de Google Drive sin mostrar secretos."
    )
    parser.add_argument("--env-file", required=True, type=Path, help="Archivo .env con LEX_DRIVE_*.")
    parser.add_argument("--root-folder-id", help="Sobrescribe LEX_DRIVE_ROOT_FOLDER_ID del archivo .env.")
    parser.add_argument("--shared-drive-id", help="Sobrescribe LEX_DRIVE_SHARED_DRIVE_ID del archivo .env.")
    parser.add_argument(
        "--test-write",
        action="store_true",
        help="Sube un PDF mínimo temporal, valida SHA-256 y lo borra de inmediato.",
    )
    args = parser.parse_args()

    try:
        env = load_env(args.env_file)
    except OSError as exc:
        print(f"Error al leer {args.env_file}: {exc.strerror or exc}", file=sys.stderr)
        return 1

    client_id = env.get("LEX_DRIVE_CLIENT_ID", "")
    client_secret = env.get("LEX_DRIVE_CLIENT_SECRET", "")
    refresh_token = env.get("LEX_DRIVE_REFRESH_TOKEN", "")
    root_id = args.root_folder_id or env.get("LEX_DRIVE_ROOT_FOLDER_ID", "")
    shared_drive_id = args.shared_drive_id or env.get("LEX_DRIVE_SHARED_DRIVE_ID") or None

    missing = [
        name
        for name, val in [
            ("LEX_DRIVE_CLIENT_ID", client_id),
            ("LEX_DRIVE_CLIENT_SECRET", client_secret),
            ("LEX_DRIVE_REFRESH_TOKEN", refresh_token),
            ("LEX_DRIVE_ROOT_FOLDER_ID", root_id),
        ]
        if not val
    ]
    if missing:
        print(f"Faltan valores requeridos: {', '.join(missing)}", file=sys.stderr)
        return 1

    try:
        token = refresh_access_token(client_id, client_secret, refresh_token)
        print("OK: refresh_token renovó access_token correctamente.")
        count = list_root(token, root_id, shared_drive_id)
        print(f"OK: lectura de la carpeta raíz verificada ({count} elementos visibles en la muestra).")
        if args.test_write:
            test_write_cycle(token, root_id)
            print("OK: subida, verificación SHA-256 y borrado de PDF temporal completados.")
    except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"FALLO: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
