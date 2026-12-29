---
name: google-drive-oauth-setup
description: Guía paso a paso para activar Google Drive API en Google Cloud, crear credenciales OAuth 2.0 (Desktop app) y obtener un refresh token offline seguro para conectar una carpeta o Unidad compartida (Shared Drive) de Google Drive con Lextratega u otro espejo de archivos. Usa esta skill siempre que alguien necesite configurar acceso OAuth a Google Drive desde Google Cloud Console, obtener `client_id` / `client_secret` / `refresh_token`, configurar las variables `LEX_DRIVE_*`, resolver errores como `disableServiceAccountKeyCreation`, `invalid_grant`, `org_internal` o `admin_policy_enforced`, o entregar instrucciones seguras a un cliente, incluso si no pide crear una "skill".
---

# Configuración de Google Cloud + Google Drive API con OAuth 2.0

Sigue esta guía en orden para habilitar acceso automático (servidor a servidor) a una carpeta o **Unidad compartida (Shared Drive)** de Google Drive mediante **OAuth 2.0**, sin usar cuentas de servicio ni claves JSON restringidas.

> **Nota de alcance:** tú haces los pasos de Google Cloud y generas el archivo `.env` privado (Pasos 1–6). El equipo técnico carga esas variables en el servidor de despliegue y activa la sincronización (Pasos 7–8).

## Antes de empezar (checklist para el usuario y su agente)

Antes de arrancar, pide al usuario que tenga listo:
1. **Sesión iniciada en el navegador** en Google Cloud Console y Google Drive con la **cuenta operativa de Google Workspace** que administrará la conexión.
2. Confirmado el rol **Gestor de contenido (Content manager)** en la **Unidad compartida** o carpeta destino (y saber qué carpeta será la padre donde se creará `Casos/`).
3. **Python 3.10+** instalado en su computadora (`python --version`, `py -3 --version` o `python3 --version`).
4. Una carpeta privada local fuera de OneDrive/Dropbox/Git (ej. `C:\Users\<usuario>\.secrets` o `~/.secrets`).

**¿Cómo ejecutar esta skill con un agente de IA?**
- **Si el agente tiene *computer use* / navegador:** abre Google Cloud Console y **verifica primero la sesión**:
  - Si **no hay sesión abierta**, **hace una pausa** y le pide al usuario que inicie sesión (usuario, contraseña y 2FA) y avise cuando esté dentro.
  - Si **ya hay una sesión iniciada**, antes de crear nada **pregunta para confirmar**: *"Por si acaso, ¿esta cuenta es la misma donde va a ir el Drive de destino (o la cuenta operativa con acceso de Gestor de contenido)?"* — así evita configurar el proyecto en una cuenta personal o equivocada.
  - Durante el proceso puede hacer los clics de los Pasos 1–4, **pausando siempre** ante aceptación de términos, elección de cuenta o el botón **"Permitir"** de OAuth. Luego ejecuta los scripts Python en local (Pasos 5 y 8).
- **Si el agente no tiene *computer use*:** pide al usuario confirmar la cuenta correcta (*"por si acaso, asegúrate de estar en la cuenta donde irá el Drive"*), lo guía clic por clic en los Pasos 1–4 y 6, y ejecuta directamente los 2 scripts Python en local (Pasos 5 y 8) cuando el usuario confirme que ya movió el JSON descargado.

## Reglas de seguridad (obligatorias)

- **Nunca** pegues `client_secret`, `refresh_token`, el archivo JSON descargado ni códigos de autorización en un chat (ni con tu asistente de IA), en Git, en Notion ni en carpetas sincronizadas (`OneDrive`, `Dropbox`, `Google Drive`).
- Usa preferiblemente una **cuenta operativa dedicada de Google Workspace** (no la cuenta personal de un socio o administrador), con rol **Gestor de contenido (Content manager)** **solo** en la carpeta o Unidad compartida destino.
- **No** uses **API key** (no permite subir archivos ni leer carpetas privadas de Drive).
- Si tu organización bloquea claves JSON de *Service Account* (`iam.managed.disableServiceAccountKeyCreation`), usa el flujo OAuth 2.0 `Desktop app` de esta guía: funciona igual en **Unidades compartidas** y en **Mi unidad**.
- **Alcance del permiso (muy importante):** el scope `https://www.googleapis.com/auth/drive` es un permiso **restringido** de Google que da acceso de lectura, escritura y borrado a **todo** lo que pueda ver la cuenta autorizada (por eso se recomienda una cuenta dedicada). El scope más acotado `drive.file` solo permite acceder a archivos/carpetas creados o abiertos por la propia app, no listar carpetas ya existentes.
- **No** uses herramientas web de terceros que te pidan pegar tu `client_secret` real.

## Paso 1: Crear o elegir el proyecto en Google Cloud

1. Inicia sesión en [Google Cloud Console](https://console.cloud.google.com/) con la **cuenta operativa de Google Workspace** (o la cuenta con permiso **Gestor de contenido** en la Unidad compartida destino). *(En Unidades compartidas no aplica el espacio personal de esa cuenta).*
2. Arriba a la izquierda, haz clic en el **selector de proyectos** → **New Project / Proyecto nuevo** (ej. `lextratega-drive-mirror`).
   - Si pide **Organization / Organización**, deja la de tu empresa.
   - **No** hace falta activar facturación ni agregar tarjeta.
3. Haz clic en **Create / Crear** y **verifica arriba** que ese proyecto nuevo quede seleccionado como activo.

## Paso 2: Habilitar Google Drive API

1. Abre el menú lateral (`☰`) → **APIs & Services → Library** (*APIs y servicios → Biblioteca*).
2. Busca **`Google Drive API`**.
3. Haz clic en **Enable / Habilitar** y espera a que quede activa.

## Paso 3: Configurar la pantalla de consentimiento (Google Auth Platform)

1. En el menú lateral (`☰`) ve a **Google Auth Platform → Overview** (*Plataforma de autenticación de Google → Resumen*; en consolas anteriores aparece como **OAuth consent screen / Pantalla de consentimiento de OAuth**).
2. Haz clic en **Get started / Comenzar** (si aún no está configurada):
   - **App name / Nombre de la app:** `Lextratega Drive Mirror` (o el nombre de tu integración).
   - **User support email:** el correo de tu cuenta de Workspace.
   - **Audience / Público (muy importante):**
     - Elige **`Internal / Interno`** si tu cuenta es de **Google Workspace** (recomendado: solo usuarios de tu dominio pueden autorizar, **no requiere verificación pública de Google** y evita el vencimiento de 7 días).
     - Elige **`External / Externo`** solo si usas `@gmail.com` personal. Agrega tu correo en **Test users / Usuarios de prueba**, sabiendo que en modo *Testing* el `refresh_token` caduca cada **7 días**. *(Nota: publicar una app `External` en producción con el scope restringido `.../auth/drive` exige verificación de Google y evaluación de seguridad CASA anual).*
   - **Contact information:** tu correo administrativo.
3. Acepta la política de datos de usuario y haz clic en **Continue / Create / Save** (*Continuar / Crear / Guardar*).

## Paso 4: Crear credenciales OAuth 2.0 (`Desktop app`)

1. Ve a **Google Auth Platform → Clients** (*Clientes*) o **APIs & Services → Credentials** (*Credenciales*).
2. Haz clic en **+ Create client / + Create credentials → OAuth client ID**.
3. Selecciona:
   - **Application type / Tipo de aplicación:** **`Desktop app`** (*Aplicación de escritorio*) — **no** elijas *Web application*.
   - **Name / Nombre:** `lextratega-drive-mirror`
4. Haz clic en **Create / Crear** y en la ventana de confirmación haz clic en **Download JSON / Descargar JSON**. *(El archivo se descargará con un nombre largo tipo `client_secret_...apps.googleusercontent.com.json`).*
5. Muévelo **fuera de Descargas y fuera de OneDrive/Dropbox** a una ruta privada y renómbralo a `google-oauth-client.json` (luego vacía la copia de Descargas/Papelera cuando termines el Paso 5).

## Paso 5: Obtener el `refresh_token` offline en local

Requisito: **Python 3.10+** instalado en tu computadora (`python --version`, `py -3 --version` o `python3 --version`). *(En Windows, si abre Microsoft Store, instala Python desde [python.org](https://www.python.org/downloads/)).*

Ejecuta el script incluido [`scripts/get_oauth_token.py`](scripts/get_oauth_token.py) **desde dentro de la carpeta `google-drive-oauth-setup`**. Solo usa biblioteca estándar de Python, incluye **PKCE (`S256`)**, escucha únicamente en `127.0.0.1` y **no imprime secretos**.

**En Windows (PowerShell):**

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.secrets" | Out-Null
# Mueve el JSON descargado a "$env:USERPROFILE\.secrets\google-oauth-client.json"
python .\scripts\get_oauth_token.py `
  --client-json "$env:USERPROFILE\.secrets\google-oauth-client.json" `
  --output-env "$env:USERPROFILE\.secrets\drive-oauth.env"
```

*(En Windows recuerda mantener `drive-oauth.env` dentro de tu perfil de usuario y restringir permisos NTFS si compartes el equipo).*

**En macOS / Linux:**

```bash
mkdir -p ~/.secrets && chmod 700 ~/.secrets
python3 ./scripts/get_oauth_token.py \
  --client-json ~/.secrets/google-oauth-client.json \
  --output-env ~/.secrets/drive-oauth.env
```

*(Si el puerto `8765` está ocupado, agrega `--port 8766`. Si tienes varias sesiones de Google abiertas, abre la URL impresa en una ventana de incógnito con la cuenta correcta).*

Al autorizar en el navegador verás `"Autorizado con exito"` y se guardarán en `drive-oauth.env`:
- `LEX_DRIVE_CLIENT_ID`
- `LEX_DRIVE_CLIENT_SECRET`
- `LEX_DRIVE_REFRESH_TOKEN`

*(Si reutilizas esta skill para un sistema distinto a Lextratega, renombra esas 3 claves según tu servicio).*

## Paso 6: Obtener los IDs de destino en Google Drive

Abre la carpeta o **Unidad compartida** en Google Drive y copia el ID al final de la URL (quitando cualquier sufijo como `?usp=drive_link` o `?resourcekey=...`):

- Ejemplo: `https://drive.google.com/drive/u/0/folders/<ESTE_ES_EL_ID>`

**Dos reglas clave para no romper la estructura:**

1. **`LEX_DRIVE_ROOT_FOLDER_ID`**: ID de la carpeta **padre** donde el sistema creará automáticamente la subcarpeta **`Casos/`**.
   - **No** apuntes esta variable a una carpeta ya llamada `Casos/` (si lo haces, creará `Casos/Casos/<cliente>/<expediente>`).
   - Para la raíz de una Unidad compartida, usa el ID de esa misma Unidad compartida.
2. **`LEX_DRIVE_SHARED_DRIVE_ID`** *(obligatorio si usas Unidad compartida)*: ID de la **raíz de la Unidad compartida** — **incluso si** `LEX_DRIVE_ROOT_FOLDER_ID` es una subcarpeta dentro de ella. Si estás dentro de una subcarpeta, vuelve a la raíz de la Unidad compartida para copiar su ID desde la URL.

## Paso 7: Entregar las variables de forma segura (equipo técnico)

Entrega el contenido de `drive-oauth.env` y los dos IDs mediante un canal cifrado / gestor de secretos (nunca por chat plano). El equipo técnico los carga en la plataforma de despliegue (variables de entorno del worker):

```env
LEX_DRIVE_ROOT_FOLDER_ID=<id_carpeta_padre_de_Casos>
LEX_DRIVE_SHARED_DRIVE_ID=<id_raiz_unidad_compartida_si_aplica>
LEX_DRIVE_CLIENT_ID=<client_id>
LEX_DRIVE_CLIENT_SECRET=<client_secret>
LEX_DRIVE_REFRESH_TOKEN=<refresh_token>
LEX_DRIVE_MIRROR_ENABLED=false
```

Deja `LEX_DRIVE_MIRROR_ENABLED=false` hasta confirmar la prueba y la estructura final de carpetas (acepta `true`, `1` o `yes` en minúsculas al activarlo y requiere reiniciar/redesplegar el worker).

*(Variables opcionales avanzadas soportadas por el código — si se cambian en compose deben reenviarse al contenedor: `LEX_DRIVE_TENANT`, `LEX_DRIVE_BATCH_LIMIT` 1..=200 por defecto 20, `LEX_DRIVE_TOKEN_URL`, `LEX_DRIVE_API_URL`).*

## Paso 8: Verificación segura y rotación

Puedes verificar todo con un solo comando usando [`scripts/verify_drive_oauth.py`](scripts/verify_drive_oauth.py) (no imprime `access_token`, `refresh_token` ni nombres de archivos):

```powershell
# Solo lectura (verifica token + acceso a la carpeta raíz)
python .\scripts\verify_drive_oauth.py --env-file "$env:USERPROFILE\.secrets\drive-oauth.env" --root-folder-id "<ID_PADRE>" --shared-drive-id "<ID_UNIDAD_SI_APLICA>"

# Con prueba de escritura (sube un PDF mínimo temporal, verifica SHA-256 y lo borra enseguida)
python .\scripts\verify_drive_oauth.py --env-file "$env:USERPROFILE\.secrets\drive-oauth.env" --root-folder-id "<ID_PADRE>" --shared-drive-id "<ID_UNIDAD_SI_APLICA>" --test-write
```

*(En macOS/Linux cambia `python` por `python3` y la ruta a `~/.secrets/drive-oauth.env`. Si los IDs ya están dentro del `.env`, puedes omitir `--root-folder-id` y `--shared-drive-id`).*

La prueba de escritura requiere rol **Gestor de contenido** (no solo Colaborador) para poder borrar el archivo temporal. Al terminar, borra cualquier copia residual de `google-oauth-client.json` en `Descargas` y vacía la papelera.

**Si una credencial se expone o un usuario sale de la empresa:**
- Revoca el acceso en `https://myaccount.google.com/permissions` (o en *Google Workspace Admin → Security → API controls*) y/o revoca el token contra `POST https://oauth2.googleapis.com/revoke`.
- Desactiva o regenera el `client_secret` en **Google Auth Platform → Clients** y repite el Paso 5 con la nueva cuenta operativa.

## Solución de problemas frecuentes

| Problema | Causa probable | Solución |
| --- | --- | --- |
| `iam.managed.disableServiceAccountKeyCreation` | La organización bloquea claves JSON de cuentas de servicio | Usar OAuth 2.0 `Desktop app` (esta guía). |
| `org_internal` en el navegador | Sesión abierta con otra cuenta fuera del dominio Workspace | Usar ventana de incógnito con la cuenta de Workspace autorizada. |
| `admin_policy_enforced` / `access_denied` | Políticas de Workspace bloquean la app aunque sea `Internal` | Un administrador debe marcarla como *Trusted / De confianza* en *Admin Console → Security → API controls → App access control*. |
| "Google hasn't verified this app" | Pantalla de consentimiento en `External` / *Testing* | Si tienes Workspace, cámbiala a `Internal`. Si es `@gmail.com` de prueba, haz clic en *Advanced → Go to ...* |
| No llega `refresh_token` | Faltó `access_type=offline` o `prompt=consent` | Repetir el Paso 5 con el script o revocar la app previa en `myaccount.google.com/permissions`. |
| `invalid_grant` | 7 días en modo *Testing*, cambio de contraseña, revocación, 6 meses sin uso o límite de tokens | Verificar `Internal`, confirmar que la cuenta siga activa y volver a generar el `refresh_token` (Paso 5). |
| `403` / `404` en Unidad compartida | Falta rol **Gestor de contenido** en la unidad o falta `LEX_DRIVE_SHARED_DRIVE_ID` | Asignar *Gestor de contenido* a la cuenta operativa y verificar ambos IDs del Paso 6. |
| `Casos/Casos/...` duplicado | `LEX_DRIVE_ROOT_FOLDER_ID` apunta a la carpeta `Casos/` en vez de su carpeta padre | Cambiarlo al ID de la carpeta padre (o la raíz de la Unidad compartida). |
| `redirect_uri_mismatch` | Se creó un cliente `Web application` en lugar de `Desktop app` | Crear un cliente nuevo tipo **`Desktop app`** (Paso 4). |
| Puerto `8765` ocupado | Otro proceso local usa ese puerto | Ejecutar el script con `--port 8766` (u otro libre). |
| `python` abre Microsoft Store (Windows) | Alias vacío de Windows | Instalar Python 3.10+ desde `python.org` o probar `py -3`. |
