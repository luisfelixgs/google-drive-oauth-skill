# google-drive-oauth-setup

Skill reutilizable para configurar acceso a **Google Drive API** mediante **OAuth 2.0 (`Desktop app`)** desde Google Cloud Console y obtener un `refresh_token` offline seguro en local (sin claves JSON de cuentas de servicio ni sitios de terceros).

## Instalación

```bash
npx skills add luisfelixgs/google-drive-oauth-skill@google-drive-oauth-setup
```

## Qué incluye

- `skills/google-drive-oauth-setup/SKILL.md`: checklist previo (compatible con agentes con o sin *computer use*), pasos en español/inglés, `Internal` vs `External`, permisos de Unidades compartidas, variables `LEX_DRIVE_*`, verificación, rotación y tabla de errores comunes.
- `skills/google-drive-oauth-setup/scripts/get_oauth_token.py`: helper local en Python 3.10+ (stdlib, PKCE `S256`, loopback `127.0.0.1`, escritura atómica `0o600`, sin imprimir secretos).
- `skills/google-drive-oauth-setup/scripts/verify_drive_oauth.py`: verificación segura de solo lectura (y prueba opcional `--test-write` con PDF mínimo temporal).

## Seguridad

Este repositorio **no** contiene credenciales, tokens, IDs reales ni datos de clientes.
