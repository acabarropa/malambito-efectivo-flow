# malambito efectivo flow

Dictado por voz para Windows y Linux. Mantén **Ctrl derecho**, habla, suelta, y el texto aparece limpio donde esté el cursor.

- **Transcripción y limpieza con Google Gemini**, gratis con tu cuenta de Google. Quita muletillas, aplica tus correcciones y pone la puntuación, sin traducir nunca.
- **Respaldo opcional con [Groq](https://console.groq.com)** si Gemini falla o llega al límite gratis.
- Ligero, sin cuentas propias, sin telemetría y sin actualizaciones automáticas.
- Necesita internet: el audio y el texto van a Gemini (o a Groq, en el respaldo).

## Instalar en Windows

Descarga `malambitoefectivoflow-…-windows.exe` de **Releases** y ábrelo. No hace falta Python ni ser administrador.

El instalador no está firmado, así que Windows puede avisar: *Más información → Ejecutar de todas formas*. Si tienes activado **Smart App Control** (Windows 11), lo bloquea sin dar esa opción: instálalo desde el código, que usa el Python oficial firmado.

Desde el código, en PowerShell (con `winget install Git.Git Python.Python.3.12` si no los tienes), dentro de la carpeta clonada:

```powershell
powershell -ExecutionPolicy Bypass -File instalar.ps1
```

## Instalar en Linux

Descarga y descomprime el `…-linux.tar.gz` de **Releases** (o clona el repo) en la carpeta donde se vaya a quedar, y dentro:

```sh
./instalar.sh
```

Instala los paquetes que faltan (apt, dnf, pacman o zypper) y crea el lanzador en el menú de aplicaciones.

- **X11:** funciona sin permisos especiales.
- **Wayland:** el sistema no deja escuchar una tecla global, así que el instalador pregunta si añade tu usuario al grupo `input`. Con ese permiso, cualquier programa tuyo podría leer el teclado; si no lo quieres, usa una sesión X11.
- **GNOME** no tiene bandeja del sistema: abre el panel desde el menú de aplicaciones.
- **Terminales:** pegan con Ctrl+Mayús+V. Si dictas sobre todo ahí, pon `"pegado": "terminal"` en la configuración.
- Las claves se guardan en GNOME Keyring o KWallet; hace falta tener uno de los dos.

## Primera vez

1. Abre malambito y pulsa **API keys**.
2. Pulsa *Conseguir una clave*, créala en Google AI Studio y pégala.

Las claves se guardan en el almacén seguro del sistema, nunca en archivos.

## Usar

| Acción | Cómo |
|---|---|
| Dictar | Mantén **Ctrl derecho**, habla, suelta |
| Manos libres | **Doble toque de Ctrl derecho** para empezar, un toque para terminar |
| Cancelar | Pulsa otra tecla mientras mantienes Ctrl derecho |

En el panel puedes cambiar la tecla, añadir **palabras especiales** (nombres que debe escribir bien), apagarlo y hacer que arranque al iniciar sesión. Cerrar la ventana no apaga malambito; para eso está **Cerrar malambito**.

## Configuración

El botón **Configuración** abre `config.json`. Está, junto al historial y el log, en `%APPDATA%\malambitoefectivoflow` (Windows) o `~/.local/share/malambitoefectivoflow` (Linux).

- `asr.motor`: `gemini` o `groq`; el otro queda de respaldo.
- `limpieza.motor`: `gemini`, `groq`, `openrouter`, `claude` o `ninguno`.
- `pegado`: `portapapeles`, `terminal` o, solo en Windows, `escribir`.

Las claves de OpenRouter y Claude se guardan con `python -m malambito.claves openrouter` (o `anthropic`), o se leen de `OPENROUTER_API_KEY` y `ANTHROPIC_API_KEY`.

## Desarrollo

```sh
python -m unittest discover -s tests   # pruebas
python tests/smoke.py                  # abre la app, la prueba y la cierra
```

GitHub Actions prueba cada cambio en Windows y Linux. Una etiqueta `v1.2.3` publica los instaladores en Releases.

---

Inspirado en [WhimprFlow](https://github.com/Blueturboguy07/WhimprFlow) (MIT), escrito desde cero en Python.
