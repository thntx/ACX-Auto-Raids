# ACX Auto Raids

**Curse** incluye un recorrido editable. **Marine, Ninja, Holiday y Ants** se añaden con las grabaciones vacías. Al actualizar, se conservan las grabaciones existentes. Puedes crear otra copia desde **Añadir raid**. Las macros normales van en una sección aparte.

[Descargar la última versión](https://github.com/thntx/ACX-Auto-Raids/releases/latest) · [Historial de versiones](https://github.com/thntx/ACX-Auto-Raids/releases)

## Windows 10 y 11 de 64 bits

En la [página de versiones](https://github.com/thntx/ACX-Auto-Raids/releases/latest), descarga el archivo que termina en `Windows-x64.exe`. Incluye Python, las dependencias de la aplicación y el modelo de lectura en inglés. Necesita [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/).

El ejecutable es experimental. La prueba automática comprueba la interfaz, el proyecto Curse y la lectura de «Raid Completed». La partida real en Windows aún está pendiente de prueba.

### Si las cartas siguen abiertas en Windows

El reproductor vuelve a leer las cartas antes de cada intento. Si la misma elección sigue en pantalla tras el primer clic, los dos reintentos usan movimiento de ratón en todo el escritorio virtual y prueban otras zonas de esa misma carta. Si detecta otra ventana sobre el punto elegido, se detiene. Tras tres clics sin confirmación puedes seleccionar la carta manualmente mientras se muestra el aviso. El registro distingue el envío del clic del cierre de la oferta.

### Si no avanza tras elegir una carta

ACX busca **Next Stage** o **Fight Boss** y pulsa en el centro del botón. Si la sala sigue en 3/3 con cero enemigos y el botón sigue visible, verifica de nuevo la posición y puede probar otros dos puntos interiores. El recorrido necesita dos lecturas de la nueva sala con enemigos para comenzar. Si ves un aviso de que el botón sigue visible, puedes pulsarlo manualmente durante la espera.

En Windows se comprueba que Roblox está bajo el cursor y se envían juntas la posición y la pulsación para los botones de avance. El registro distingue el estado del botón izquierdo en Windows de la confirmación visual de que se ha cargado la sala.

### Comprobar la captura de Windows

Si el cursor no se mueve durante la primera elección, detén la reproducción con **F9**. Pulsa **Comprobar pantalla** junto a **Mejor buff** y luego **Comprobar**. Vuelve a Roblox en los siguientes 30 segundos, con las cartas visibles. Espera unos segundos y vuelve a la aplicación. La prueba muestra una vista previa del área del juego, el tamaño capturado y los títulos que puede reconocer. No envía controles ni guarda imágenes en disco.

Si la imagen sale negra, coloca Roblox en modo ventana y deja toda la ventana visible. Si la imagen es correcta y se reconocen las cartas, cierra la prueba, vuelve al juego y pulsa **F9** para retomar la elección.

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

1. Pon el juego en inglés. Pulsa **RAID 1 › CHEST 4** debajo de la secuencia para elegir las posiciones del selector **Teams**, numeradas del 1 al 5 de arriba abajo. Estos ajustes son comunes a las raids. Empieza con el equipo RAID equipado.
2. Entra en la raid elegida y mantén Roblox visible y en primer plano. Curse está preparado para Curse City en Tier 14. La aplicación no cambia de dificultad.
3. En las plantillas vacías, graba los tramos con **F8** para iniciar y terminar. Revisa los movimientos antes de guardar. En las raids estándar, las tres etapas comparten el recorrido. Usa **F3** para marcar las dos esperas entre zonas. Holiday tiene dos recorridos, para las salas 1–4 y 5–9, y ofrece tres cartas.
4. Pulsa **F9** para iniciar o detener. **F12** pausa o reanuda. En Linux, acepta el permiso de pantalla si aparece y vuelve al juego.

### Cofres

Graba la **E** del primer cofre en **Cofres**. El reproductor espera a que se despeje la sala del jefe y equipa CHEST. Reproduce la **E** grabada aunque el aviso esté tapado. Si el cofre está fuera de alcance, espera su apertura automática y cierra la recompensa con un clic en una zona libre. Para volver a RAID exige un resultado con **Retry**. Si no puede verificarlo, se detiene y conserva CHEST. Comprueba el equipo antes de reiniciar manualmente.

**Key Chest** se activa por separado para cada raid y empieza desactivado. Cada apertura consume **una Raid Key**. Deja que el programa gestione el segundo cofre sin grabar sus teclas.

Tras la primera E y el cierre de la recompensa, el reproductor pulsa **H** y busca **Raid Key** en la cuadrícula visible de **Inventory**. No escribe en el buscador ni desplaza la lista. Si no ve la llave, omite el segundo cofre. Si la reconoce, cierra el inventario con H, mantiene **A** durante 0,25 segundos y pulsa **E** una sola vez aunque el aviso esté tapado. Si ya está abierto el panel final o si la primera recompensa tarda más de 15 segundos en aparecer, se omite el intento de gastar la llave.

Con el panel **Raid Completed** abierto, la aplicación hace un clic en una zona libre, abre **Champions** con **C**, vuelve al equipo RAID y cierra el menú. En bucle, comprueba de nuevo el panel y elige **Retry** entre **Return** y **Next Tier**. También puedes pulsar F9 desde ese panel después de abrir los cofres a mano.

### Retomar Holiday con F9

Con **Mejor buff** activo, puedes pulsar **F9** con las tres cartas abiertas, al entrar en la sala 5 o delante de **Fight Boss**. El reproductor comprueba dos veces la pantalla antes de avanzar. Si ya no quedan enemigos en la sala 4 o 9, espera la elección de cartas o el cambio de pantalla. Después de pulsar **Fight Boss**, espera a ver al jefe vivo en **1/1** antes de iniciar su recorrido.

Para retomar desde otra sala intermedia, en **Puntos de espera** asigna al final de la sala anterior un único punto con su número y **0 enemigos**, entre dos movimientos. Por ejemplo, para empezar en la sala 6 marca el final de la 5. Las paradas con enemigos restantes sirven para esperar dentro de la sala. Si falta una referencia clara, se detiene y te indica qué punto revisar. El contador identifica la sala, pero no la posición del personaje dentro de ella.

La reanudación solo afecta a la primera vuelta. Después de **Retry** se usa el recorrido completo.

### Puntos de espera en Holiday

En **Puntos de espera → Solo en puntos** puedes elegir la sala de cada parada y el número máximo de enemigos para seguir. El valor 0 espera a que se vacíe la sala. Los valores positivos sirven para una parada intermedia antes de avanzar hacia otro grupo. Se necesitan dos lecturas seguidas dentro del límite o dos lecturas de una sala posterior. En el segundo tramo se reconoce tanto el contador continuo de nueve salas como la numeración local de cinco salas.

Una parada con un límite positivo se reanuda si pasan 4 segundos sin poder leer el contador, 12 segundos sin progreso o 60 segundos en total. Estos tiempos no se aplican al final del recorrido ni a la comprobación del jefe. Los proyectos sin ajustes de sala conservan sus esperas anteriores.

### Reintentos y límites

Deja **Ending** vacío para que se gestione el reintento al grabar la E del cofre. En bucle, se reconocen **Out of Time** y **Raid Completed**. Tras pulsar **Retry**, se confirma el diálogo si aparece. Si el juego entra directamente en la sala inicial, se verifican dos veces los contadores antes de moverse. Si la partida quedó en **Retry Raid**, F9 puede reanudar desde el diálogo.

Las raids estándar comparten el límite de **15 victorias por hora local**. Al alcanzarlo, la aplicación espera hasta la hora en punto antes del siguiente Retry. Holiday se detiene al llegar a **25 victorias al día** y no tiene límite horario. Las derrotas no suman.

La detección visual puede fallar con efectos, menús superpuestos o cambios del juego. Comprueba las primeras vueltas. Usa la aplicación únicamente donde se permita la automatización.

## Registro de diagnóstico

El registro local está activo desde el arranque en Windows y Linux. Si se atasca la partida, pulsa **F9** para detener la reproducción. Abre **Registro** en la barra lateral o al terminar una reproducción y pulsa **Exportar ZIP**. Si la aplicación se cerró, vuelve a abrirla y exporta el informe. Puedes revisarlo antes de compartirlo. La aplicación no lo envía automáticamente.

El archivo `resumen.txt` recoge sesiones, avisos y últimos cambios. La carpeta `registros` contiene una línea JSON por evento, con hora UTC, sesión, número de evento y milisegundos desde el arranque. Cuando procede, incluye vuelta y tramo, empezando por el tramo 0. Cada diez segundos de actividad del reproductor o del lector de cartas se registra en qué funciones se encuentra. Si hubo un error, `ultimo-error.jsonl` conserva hasta 1.500 eventos de contexto, incluido el error. Algunos pueden repetirse en el historial.

El informe incluye información técnica del sistema y la aplicación, ajustes de raid, tiempos de movimiento, acciones enviadas por el reproductor, posiciones de clic dentro del juego, cambios de foco, calidad de captura, contadores, cartas reconocidas y su prioridad, equipos, cofres, reintentos y errores. No contiene imágenes, el texto libre leído en pantalla, los nombres de las ventanas ni los archivos de proyectos. Durante una grabación se registran el estado, los marcadores y el total de acciones, sin copiar las pulsaciones grabadas.

Se conservan hasta diez archivos de 4 MiB y el contexto del último error. Están en `%LOCALAPPDATA%\acx-auto-raids\logs` o `~/.local/share/acx-auto-raids/logs`. Si el programa se cierra de forma abrupta, los últimos eventos pendientes de escritura podrían faltar. Para investigar un incidente, conviene exportar el informe al terminar.

## Atajos personalizados

En **Atajos** haz clic en la tecla de cada acción, pulsa la nueva combinación y guarda. Puedes combinar una tecla con Ctrl, Alt, Shift y Win o Super. La × quita una asignación. Para intercambiar dos atajos, borra primero una de las asignaciones. Los perfiles anteriores siguen disponibles y se conserva el último perfil personalizado en este equipo.

Por defecto, F8 controla la grabación, F9 la reproducción, F12 la pausa y F3 los puntos de espera. Deshacer y Rehacer solo actúan en el editor. Los ejemplos del manual usan estos valores. Evita las combinaciones reservadas por tu sistema y las teclas que necesites para jugar. Windows trata las dos teclas Enter como una sola.

## Actualizaciones y datos

ACX consulta la última publicación estable de GitHub al arrancar y cada 15 minutos. En **Versiones** puedes elegir 5, 15, 30 o 60 minutos. Descarga el paquete en segundo plano y verifica su firma Ed25519 antes de instalarlo en una carpeta aparte. Si falla, la versión activa se mantiene y la comprobación se repite más tarde.

Cuando la actualización esté instalada, verás un aviso arriba. Pulsa **Reiniciar ACX** al terminar la sesión o vuelve a abrir la aplicación más tarde. El reinicio guarda la biblioteca y solo se permite cuando no hay grabaciones, reproducciones o lecturas de cartas activas. Si quieres usar la copia original, añade `--bundled` al comando de inicio.

La biblioteca y las victorias se guardan en `%LOCALAPPDATA%\acx-auto-raids` o en `~/.local/share/acx-auto-raids`. La detección se hace localmente. La aplicación no solicita contraseñas de Roblox o GitHub ni envía grabaciones o capturas a GitHub.

El modelo de inglés de Tesseract se distribuye con su [aviso de atribución](app/ocr/legal/tesseract-ocr-eng.txt) y [licencia Apache 2.0](app/ocr/legal/Apache-2.0.txt).
