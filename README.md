# ACX Auto Raids

**Curse** incluye un recorrido editable y **Holiday** empieza con una plantilla vacía. Las grabaciones existentes se conservan al actualizar, incluidas las de las raids que están ocultas. **Añadir raid** permite crear otra copia. Las macros normales tienen su propia sección.

En **Ajustes** puedes elegir español, inglés o catalán y un tema claro u oscuro. Por defecto, ACX sigue el idioma y el tema del sistema. Si el idioma no está disponible, utiliza el inglés. El reconocimiento de Roblox sigue leyendo los textos del juego en inglés.

Durante una espera de combate, incluido el jefe, ACX intenta desbloquear el recorrido si el número de enemigos permanece fijo por encima del objetivo durante 10 segundos. Pulsa la última dirección del tramo durante 0,5 segundos. Cada 10 segundos más sin cambios, alterna entre W y S o entre A y D y alarga la pulsación 0,5 segundos. El movimiento se interrumpe al pausar o detener la reproducción. El contador tiene que seguir siendo legible y un cambio de sala o de enemigos reinicia la secuencia. Esta función está siempre activa y respeta los límites de los separadores.

[Descargar la última versión](https://github.com/thntx/ACX-Auto-Raids/releases/latest) · [Historial de versiones](https://github.com/thntx/ACX-Auto-Raids/releases)

## Windows 10 y 11 de 64 bits

En la [página de versiones](https://github.com/thntx/ACX-Auto-Raids/releases/latest), descarga el archivo que termina en `Windows-x64.exe`. Incluye Python, las dependencias de la aplicación y el modelo de lectura en inglés. Necesita [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/).

El ejecutable es experimental. La prueba automática comprueba la interfaz, el proyecto Curse y la lectura de «Raid Completed». La partida real en Windows aún está pendiente de prueba.

### Si las cartas siguen abiertas en Windows

El reproductor vuelve a leer las cartas antes de cada intento. Si la misma elección sigue en pantalla tras el primer clic, vuelve a comprobar las prioridades y pulsa en el centro de la carta. Si detecta otra ventana sobre el punto elegido en Windows, se detiene. El registro distingue el envío del clic del cierre de la oferta.

### Si no avanza tras elegir una carta

ACX busca **Next Stage** o **Fight Boss** en dos capturas y vuelve a comprobar el botón al colocar el cursor. Si el texto pierde contraste, ajusta la lectura de las letras al brillo local. Si la comprobación falla, aparta el cursor, espera 2,5 segundos y vuelve a localizar el botón. Puede probar otros dos puntos interiores para dejar las letras despejadas. Si mueves el cursor, ACX omite el movimiento de retirada.

Si el clic se envía y la sala tarda en cambiar, ACX busca de nuevo el botón tras 2,5 segundos. Solo repite la pulsación si identifica el mismo botón y el contador sigue al final de la etapa o no se puede leer. Confirma la nueva sala dos veces antes de iniciar el recorrido. Los eventos `stage.press`, `click.cancelled` y `stage.loaded` permiten distinguir el intento, la cancelación y la carga.

También se comprueba si el selector de equipo o un aviso de recompensa siguen abiertos. Solo se repite una acción de este tipo si continúa disponible el mismo control. Los clics grabados y el uso de una Raid Key mantienen su comportamiento original.

En Windows se comprueba que Roblox está bajo el cursor y se envían juntas la posición y la pulsación para los botones de avance. El registro distingue el estado del botón izquierdo en Windows de la confirmación visual de que se ha cargado la sala.

### Comprobar la captura de Windows

Si el cursor no se mueve durante la primera elección, detén la reproducción con **F9**. Pulsa el lápiz junto al nombre de la raid, elige **Comprobar pantalla** y luego **Comprobar**. Vuelve a Roblox en los siguientes 30 segundos, con las cartas visibles. Espera unos segundos y vuelve a la aplicación. La prueba muestra una vista previa del área del juego, el tamaño capturado y los títulos que puede reconocer. No envía controles ni guarda imágenes en disco.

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

Abre la aplicación con el lanzador de Python. El archivo HTML permite editar en el navegador y previsualizar las macros normales.

## Primera partida

1. Pon el juego en inglés. Pulsa **RAID 1 › CHEST 4** debajo de la secuencia para elegir las posiciones del selector **Teams**, numeradas del 1 al 5 de arriba abajo. Estos ajustes son comunes a las raids. Empieza con el equipo RAID equipado.
2. Entra en la raid elegida y mantén Roblox visible y en primer plano. Curse está preparado para Curse City en Tier 14. La aplicación no cambia de dificultad.
3. En las plantillas vacías, graba los tramos con **F8** para iniciar y terminar. Revisa los movimientos antes de guardar. En las raids estándar, las tres etapas comparten el recorrido. Usa **F3** para marcar dónde termina cada sala. Holiday tiene dos recorridos, para las salas 1–4 y 5–9, y ofrece tres cartas.
4. Pulsa **F9** para iniciar o detener. **F12** pausa o reanuda. En Linux, acepta el permiso de pantalla si aparece y vuelve al juego.

### Insertar una toma en una grabación existente

1. Abre una macro, un recorrido o el tramo del jefe. Pulsa **Grabar** y elige **Dónde insertar la toma**. Puedes elegir el principio, el final o una acción de la lista. Si hay un separador entre acciones, puedes colocar la toma antes o después de la espera.
2. Graba los movimientos nuevos. **F8** inicia y detiene la toma. Si empiezas directamente con el atajo, puedes elegir la posición al terminar.
3. Revisa la posición y pulsa **Insertar toma** o **Añadir al final**. Se conservan las acciones posteriores, los límites de enemigos y los tiempos de las pulsaciones. Puedes revertir la inserción con **Deshacer**. Usa **Sustituir** solo si quieres reemplazar el tramo o la macro completos.

Para insertar en medio de una pulsación, divide primero el paso con las tijeras. Al insertar entre las mitades, los controles se sueltan y vuelven a pulsarse al reanudar el paso. Al insertar, ACX desplaza las esperas que quedan después de la toma. Revisa los nuevos puntos marcados con **F3** y ajusta sus límites.

### Añadir pulsaciones dentro de un paso

Abre el lápiz del paso y elige **Añadir pulsación**. Indica la tecla, el inicio en segundos desde el principio de ese paso y la duración. Puedes añadir varias pulsaciones y mantener otras teclas a la vez. Cada pulsación debe caber dentro del paso y debes soltar la tecla antes de pulsarla de nuevo.

En un paso con **W**, **Doble salto** propone dos pulsaciones de Espacio de 60 ms. Empiezan 230 ms y 80 ms antes de soltar la última W. Puedes ajustar los tiempos antes de guardar. La duración del paso y los separadores se conservan.

### Fusionar dos pasos

En las raids y en las macros normales, **Fusionar** aparece junto a la tecla del segundo paso cuando los dos mantienen la misma tecla principal. La unión suma las dos duraciones y elimina la pausa entre ellas. Por ejemplo, dos pulsaciones de W de 2 s y 3 s producen una W continua de 5 s. Se conservan los saltos y las demás acciones simultáneas. Los puntos de espera posteriores se desplazan con sus movimientos.

Las tijeras permiten dividir un paso. Para volver a unir las mitades usa **Fusionar** en la segunda. La unión recupera los eventos originales, incluso en un arrastre del ratón. Si hay un separador entre los pasos, puedes moverlo antes de unirlos. **Deshacer** recupera las dos filas y la pausa original.

### Cofres

En **Jefe**, graba solo el acercamiento. Todas las raids usan la apertura de cofres y el final de Curse. Cuando se despeja la sala del jefe, el reproductor equipa CHEST y pulsa **E** aunque el aviso esté tapado. Si el cofre está fuera de alcance, espera su apertura automática y cierra la recompensa con un clic en una zona libre. Para volver a RAID exige un resultado con **Retry**. Si no puede verificarlo, se detiene y conserva CHEST. Comprueba el equipo antes de reiniciar manualmente.

**Key Chest** se activa por separado para cada raid y empieza desactivado. Cada apertura consume **una Raid Key**. Deja que el programa gestione el segundo cofre sin grabar sus teclas.

Tras la primera E y el cierre de la recompensa, el reproductor pulsa **H** y busca **Raid Key** en la cuadrícula visible de **Inventory**. No escribe en el buscador ni desplaza la lista. Si no ve la llave, omite el segundo cofre. Si la reconoce, cierra el inventario con H, mantiene **A** durante 0,25 segundos y pulsa **E** una sola vez aunque el aviso esté tapado. Si ya está abierto el panel final o si la primera recompensa tarda más de 15 segundos en aparecer, se omite el intento de gastar la llave.

Con el panel **Raid Completed** abierto, la aplicación hace un clic en una zona libre, abre **Champions** con **C**, vuelve al equipo RAID y cierra el menú. Comprueba de nuevo el panel y elige **Retry** entre **Return** y **Next Tier**. También puedes pulsar F9 desde ese panel después de abrir los cofres a mano.

### Retry en ventanas pequeñas

El lector amplía el recorte de las letras cuando el tamaño de la ventana dificulta la lectura. Comprueba el título de la pantalla de resultados y la etiqueta **Retry** antes de volver al equipo RAID. El registro incluye el tamaño y la posición del botón y qué textos se han reconocido en el banner superior.

### Retomar una raid con F9

ACX lee varias veces la pantalla antes de moverse. Empieza por el primer movimiento compatible con la etapa y la sala detectadas. Si siguen quedando enemigos, empieza al principio de la sala, aunque ya se cumpla algún límite intermedio. Un contador a cero confirmado permite pasar al siguiente tramo. Al terminar la etapa espera las cartas o el botón de avance. Si no puede confirmar la ubicación ni reconocer una pantalla de transición, detiene la reproducción.

- En **Recorrido ×3**, si ya estás en la zona 2 o 3, F9 empieza después de la espera a cero de la sala anterior. Si una tecla cruza ese punto, la mantiene solo durante el tiempo que le quedaba. Cuando el título de la etapa es ilegible y las rutas coinciden, usa la ruta común y verifica la etapa al cerrar las cartas.
- En **Holiday**, se admiten tanto el contador continuo de nueve salas como los contadores de cuatro y cinco salas. F9 usa el último cierre de sala anterior, sin saltarse las esperas parciales de la sala actual.

El contador no indica la posición exacta dentro de la sala. Usa **F12** para pausar y volver al mismo instante de la reproducción. F9 solo recorta la primera vuelta. Después de **Retry** se usa el recorrido completo.

### Ritmo y separadores

**Pausa** ajusta el intervalo común de los movimientos de cada raid. Por defecto es de **0,1 s**. El primer movimiento comienza de inmediato. Se conservan las duraciones de las pulsaciones, las combinaciones y los gestos del ratón. También puedes volver a **Usar las pausas de la grabación**. El tiempo de cabecera es la duración base y puede variar con el combate. Durante la reproducción se muestran los últimos tiempos medidos de enemigos, equipo, cartas y botones.

Cada sala debe tener un separador de **Fin de sala** que espere a que queden **0 enemigos**. En **Recorrido ×3** se comparten tres cierres entre las tres etapas. Holiday tiene cuatro en el primer tramo y cinco en el segundo. Si faltan cierres, aparecen al final de la grabación. Puedes arrastrarlos, usar las flechas o pulsar el lápiz para elegir una posición o un segundo exacto. Si hay salas desordenadas, el aviso y F9 te llevan al punto que tienes que mover.

Al eliminar acciones, cada separador se queda delante de la siguiente acción. Si también la eliminas, el separador pasa a la siguiente que quede o al final del tramo. Las esperas que coincidan conservan su orden y sus límites. **Deshacer** recupera tanto la acción como las posiciones originales.

Para añadir una espera intermedia, pulsa la bandera de una acción o el **+** del cierre de sala. Elige la sala y un límite de 1 a 99. Puedes encadenar varias esperas en una sala. Por ejemplo, espera hasta que queden 4 enemigos, avanza y espera a 0. Solo se pueden eliminar las esperas intermedias.

Cada separador sustituye la pausa común. El valor inicial de **0 enemigos** espera a que la zona quede vacía. Con **4**, por ejemplo, se avanza cuando quedan cuatro enemigos o menos. Si se ha visto el contador por encima del límite en la misma sala, se piden dos lecturas válidas seguidas. Si las primeras cifras ya están por debajo o justo en el límite, se requieren seis lecturas consecutivas sin aumentos. Una cifra ilegible interrumpe la confirmación. En las paradas con límite positivo se comprueba la posición del contador de enemigos a la izquierda del reloj. El registro incluye las coordenadas del contador y las lecturas a distintos niveles de contraste. Una zona ya superada se omite. Si el contador no se puede leer durante la espera, puedes saltarla manualmente con **F3**. El final del recorrido sigue exigiendo que la sala esté despejada o que se confirmen las cartas.

La repetición de las raids, el ajuste a la ventana y la selección de cartas son automáticos. Si una carta tarda en mostrar el título, ACX vuelve a evaluar su prioridad y comprueba la elección antes de reintentar el clic. El puntero permanece en el centro de la carta si ya está colocado. Para cambiar el orden de los beneficios, pulsa el lápiz junto al nombre de la raid y elige **Prioridad de cartas**. Las macros normales mantienen sus propios tiempos, la vista previa y la opción de bucle.

### Reintentos y límites

El programa reconoce **Out of Time** y **Raid Completed**. Tras pulsar **Retry**, confirma el diálogo si aparece. Si el juego entra directamente en la sala inicial, verifica dos veces los contadores antes de moverse. Si la partida quedó en **Retry Raid**, F9 puede reanudar desde el diálogo.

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
