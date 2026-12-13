# ACX Auto Raids

Edición de escritorio para **Curse**. Incluye una sola raid con tres etapas, selección de cartas, jefe, cofre y reintento. El recorrido se puede editar o volver a grabar. Las macros normales van en una sección aparte.

[Descargar la última versión](https://github.com/thntx/ACX-Auto-Raids/releases/latest) · [Historial de versiones](https://github.com/thntx/ACX-Auto-Raids/releases)

## Windows 10 y 11 de 64 bits

En la [página de versiones](https://github.com/thntx/ACX-Auto-Raids/releases/latest), descarga el archivo que termina en `Windows-x64.exe`. Incluye Python, las dependencias de la aplicación y el modelo de lectura en inglés. Necesita [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/).

El ejecutable es experimental. La prueba automática comprueba la interfaz, el proyecto Curse y la lectura de «Open Chest». La partida real en Windows aún está pendiente de prueba.

### Alternativa desde el código fuente en Windows

Si prefieres usar el ZIP, instala Python 3.12 de 64 bits, descomprime el archivo completo y abre PowerShell dentro de la carpeta que contiene `ACX Auto Raids.py`. Ejecuta estos comandos una vez para preparar el entorno local.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.txt
```

Para abrir la aplicación ejecuta este comando.

```powershell
.\.venv\Scripts\python.exe ".\ACX Auto Raids.py"
```

La reproducción usa la ventana activa del cliente de escritorio RobloxPlayerBeta. No está probada en una partida real de Windows. La edición de Windows solo reconoce Roblox como destino.

## Linux con GNOME y Sober

Requiere Python 3.11 o posterior con los módulos de sistema PyGObject, GTK 3, WebKit2GTK 4.1 y GStreamer 1.0, el complemento PipeWire, el portal de escritorio de GNOME y la extensión de seguimiento de CrossMacro para GNOME (`crossmacro@zynix.net`). Cierra la aplicación CrossMacro para evitar conflictos y deja habilitada la extensión. La grabación y los atajos necesitan acceso a los controles de entrada de la sesión. No ejecutes la aplicación como administrador.

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements-linux.txt
.venv/bin/python "ACX Auto Raids.py"
```

Abre la aplicación con el lanzador de Python. El archivo HTML solo permite editar y previsualizar en el navegador.

## Primera partida

1. Pon el juego en inglés y coloca los equipos de combate y de cofre en las posiciones 1 y 4 del selector **Teams**. Equipa el primero.
2. Entra en Curse City, Tier 14. El programa no cambia de dificultad. Mantén Roblox visible y en primer plano.
3. Pulsa **F9** para iniciar o detener. **F12** pausa o reanuda. En Linux, acepta el permiso de pantalla si aparece y vuelve al juego.
4. Si necesitas modificar el recorrido, usa **F8** para iniciar y terminar la grabación. Usa **F3** para marcar las dos esperas entre zonas. Las tres etapas comparten el recorrido. Revisa los movimientos antes de guardar.

El reproductor espera a que se despeje la sala del jefe. Después equipa el equipo 4. Solo pulsa E si lee **Open Chest** dos veces. Si el cofre está fuera de alcance, espera su apertura automática. Para volver al equipo 1 exige un resultado con **Retry**. Si no puede verificarlo, se detiene y conserva el equipo 4. Comprueba el equipo antes de reiniciar manualmente.

En bucle, reconoce **Out of Time** y **Raid Completed**. Tras pulsar **Retry**, confirma el diálogo si aparece. Si el juego entra directamente en la sala inicial, verifica dos veces los contadores antes de moverse. Si la partida quedó en **Retry Raid**, F9 puede reanudar desde el diálogo. Cuenta hasta **15 victorias por hora local**. Al alcanzar el límite espera antes del siguiente Retry hasta la hora en punto. Las derrotas no suman. La detección visual puede fallar con efectos, menús superpuestos o cambios del juego. Comprueba las primeras vueltas. Usa la aplicación únicamente donde se permita la automatización.

## Actualizaciones y datos

Al arrancar se consulta la última publicación estable de GitHub. Si hay una nueva, pulsa **Actualizar** en la barra lateral cuando no haya una sesión activa. Se verifica la firma Ed25519 del paquete antes de instalarlo en una carpeta nueva. Cierra y vuelve a abrir el lanzador para activar la actualización. Si quieres usar la copia original, añade `--bundled` al comando de inicio.

La biblioteca y las victorias se guardan en `%LOCALAPPDATA%\acx-auto-raids` o en `~/.local/share/acx-auto-raids`. La detección se hace localmente. La aplicación no solicita contraseñas de Roblox o GitHub ni envía grabaciones o capturas a GitHub.

El modelo de inglés de Tesseract se distribuye con su [aviso de atribución](app/ocr/legal/tesseract-ocr-eng.txt) y [licencia Apache 2.0](app/ocr/legal/Apache-2.0.txt).
