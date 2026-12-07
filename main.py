import asyncio
import json
import os
import time
from datetime import datetime
import flet as ft
import flet_audio as fta
import flet_audio_recorder as ftr
import websockets

async def main(page: ft.Page):
    page.title = "RadioDirecto"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0B141A"
    page.padding = 0

    temp_dir = os.getenv("TMPDIR") or os.getenv("TEMP") or "."
    ruta_salida = os.path.join(temp_dir, "ptt_directo.m4a")
    ruta_config = os.path.join(temp_dir, "radiodirecto_config.json")

    config = {}
    if os.path.exists(ruta_config):
        try:
            with open(ruta_config, "r", encoding="utf-8") as f:
                config = json.load(f)
        except Exception:
            config = {}

    def guardar_config():
        try:
            with open(ruta_config, "w", encoding="utf-8") as f:
                json.dump(config, f)
        except Exception:
            pass

    modo_guardado = config.get("modo_red", "local")
    direccion_guardada = config.get("direccion_srv", "192.168.0.4:8765")
    mi_nombre_guardado = config.get("mi_nombre", "Bodega 3")
    mi_numero_guardado = config.get("mi_numero", "103")
    destino_guardado = config.get("destino", "101")

    grabando = False
    canal_ocupado = False
    ws_conexion = None
    tarea_red = None
    usuarios_en_linea = []

    recorder = ftr.AudioRecorder()
    player = fta.Audio(autoplay=False)
    page.services.extend([recorder, player])

    # --- ENCABEZADO SUPERIOR ESTILO WHATSAPP ---
    avatar_destino = ft.CircleAvatar(
        content=ft.Icon(ft.Icons.PERSON, color=ft.Colors.WHITE, size=22),
        bgcolor="#00A884",
        radius=20,
    )

    txt_nombre_destino = ft.Text(
        f"Extensión #{destino_guardado}",
        size=16,
        weight=ft.FontWeight.BOLD,
        color=ft.Colors.WHITE,
        overflow=ft.TextOverflow.ELLIPSIS,
    )

    txt_subtitulo_destino = ft.Text(
        "Sin conexión al servidor",
        size=12,
        color="#8696A0",
        overflow=ft.TextOverflow.ELLIPSIS,
    )

    def alternar_config(e):
        panel_perfil.visible = not panel_perfil.visible
        page.update()

    # --- DIRECTORIO / BUSCADOR DE USUARIOS ---
    lista_resultados_ui = ft.Column(spacing=6, scroll=ft.ScrollMode.AUTO, height=250)

    def seleccionar_usuario(num, nom):
        input_destino.value = num
        txt_nombre_destino.value = f"{nom} (#{num})" if num != "000" else nom
        txt_subtitulo_destino.value = "🟢 En línea"
        txt_subtitulo_destino.color = "#00A884"
        avatar_destino.content = ft.Icon(
            ft.Icons.CAMPAIGN if num == "000" else ft.Icons.PERSON,
            color=ft.Colors.WHITE,
            size=22,
        )
        config["destino"] = num
        guardar_config()
        dialogo_directorio.open = False
        page.update()

    def renderizar_lista_directorio(filtro=""):
        lista_resultados_ui.controls.clear()
        texto = filtro.strip().lower()
        encontrados = [
            u for u in usuarios_en_linea
            if texto in u["nombre"].lower() or texto in u["numero"].lower()
        ]
        if not encontrados:
            lista_resultados_ui.controls.append(
                ft.Text("No hay usuarios conectados con ese dato.", size=13, color="#8696A0")
            )
        else:
            for u in encontrados:
                num = u["numero"]
                nom = u["nombre"]
                ocup = u.get("ocupado", False)
                color_punto = ft.Colors.AMBER_400 if ocup else "#00A884"
                lista_resultados_ui.controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.CircleAvatar(
                                    content=ft.Icon(
                                        ft.Icons.CAMPAIGN if num == "000" else ft.Icons.PERSON,
                                        size=18,
                                        color=ft.Colors.WHITE,
                                    ),
                                    bgcolor="#2A3942",
                                    radius=18,
                                ),
                                ft.Column(
                                    [
                                        ft.Text(nom, size=14, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                                        ft.Text(f"Extensión #{num}", size=12, color="#8696A0"),
                                    ],
                                    spacing=1,
                                    expand=True,
                                ),
                                ft.Icon(ft.Icons.CIRCLE, size=10, color=color_punto),
                            ],
                            spacing=10,
                        ),
                        padding=8,
                        border_radius=10,
                        bgcolor="#1F2C34",
                        on_click=lambda e, n=num, m=nom: seleccionar_usuario(n, m),
                    )
                )
        page.update()

    input_buscador = ft.TextField(
        hint_text="Buscar nombre o número...",
        prefix_icon=ft.Icons.SEARCH,
        text_size=14,
        dense=True,
        border_radius=20,
        bgcolor="#1F2C34",
        border_color="transparent",
        on_change=lambda e: renderizar_lista_directorio(e.control.value),
    )

    dialogo_directorio = ft.AlertDialog(
        bgcolor="#111B21",
        title=ft.Text("Directorio en vivo", size=17, weight=ft.FontWeight.BOLD),
        content=ft.Container(
            content=ft.Column([input_buscador, lista_resultados_ui], tight=True, spacing=10),
            width=300,
        ),
        actions=[
            ft.TextButton(
                "Cerrar",
                on_click=lambda e: setattr(dialogo_directorio, "open", False) or page.update(),
            )
        ],
    )
    page.overlay.append(dialogo_directorio)

    async def abrir_directorio(e=None):
        input_buscador.value = ""
        if ws_conexion:
            await ws_conexion.send(json.dumps({"accion": "listar"}))
        renderizar_lista_directorio()
        dialogo_directorio.open = True
        page.update()

    def limpiar_chat(e=None):
        historial_chat.controls.clear()
        page.update()

    header_chat = ft.Container(
        content=ft.Row(
            [
                avatar_destino,
                ft.Column(
                    [txt_nombre_destino, txt_subtitulo_destino],
                    spacing=1,
                    expand=True,
                ),
                    ft.IconButton(
                    icon=ft.Icons.PEOPLE_ALT_OUTLINED,
                    icon_color=ft.Colors.WHITE,
                    icon_size=22,
                    tooltip="Buscar usuarios",
                    on_click=abrir_directorio,
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE_SWEEP_OUTLINED,
                    icon_color=ft.Colors.WHITE,
                    icon_size=22,
                    tooltip="Limpiar mensajes",
                    on_click=limpiar_chat,
                ),
                ft.IconButton(
                    icon=ft.Icons.MORE_VERT,
                    icon_color=ft.Colors.WHITE,
                    icon_size=22,
                    tooltip="Ajustes de perfil y red",
                    on_click=alternar_config,
                ),
                ft.IconButton(
                    icon=ft.Icons.PEOPLE_ALT_OUTLINED,
                    icon_color=ft.Colors.WHITE,
                    icon_size=22,
                    tooltip="Buscar usuarios",
                    on_click=abrir_directorio,
                ),
                ft.IconButton(
                    icon=ft.Icons.MORE_VERT,
                    icon_color=ft.Colors.WHITE,
                    icon_size=22,
                    tooltip="Ajustes de perfil y red",
                    on_click=alternar_config,
                ),
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor="#1F2C34",
        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
    )
    # --- PANEL PLEGABLE DE PERFIL Y SERVIDOR ---
    txt_mi_estado_red = ft.Text("⚪ Desconectado", size=12, color="#8696A0")

    def al_cambiar_modo(e):
        if selector_modo.value == "local":
            input_direccion.label = "IP Local (ej. 192.168.0.3:8765)"
        else:
            input_direccion.label = "URL Nube / Túnel (sin https://)"
        page.update()

    selector_modo = ft.RadioGroup(
        value=modo_guardado,
        on_change=al_cambiar_modo,
        content=ft.Row(
            [
                ft.Radio(value="local", label="Wi-Fi Local"),
                ft.Radio(value="distancia", label="Internet"),
            ],
            alignment=ft.MainAxisAlignment.SPACE_EVENLY,
        ),
    )

    input_direccion = ft.TextField(
        value=direccion_guardada,
        label="IP Local (ej. 192.168.0.3:8765)" if modo_guardado == "local" else "URL Nube / Túnel (sin https://)",
        text_size=13,
        dense=True,
        border_radius=10,
    )

    input_mi_nombre = ft.TextField(
        value=mi_nombre_guardado,
        label="Mi Nombre / Puesto",
        text_size=13,
        dense=True,
        border_radius=10,
        expand=2,
    )

    input_mi_numero = ft.TextField(
        value=mi_numero_guardado,
        label="Mi N°",
        text_size=13,
        keyboard_type=ft.KeyboardType.NUMBER,
        dense=True,
        border_radius=10,
        expand=1,
    )

    async def conectar_servidor(e=None):
        nonlocal tarea_red, ws_conexion
        if not input_direccion.value.strip() or not input_mi_numero.value.strip():
            return

        config["modo_red"] = selector_modo.value
        config["direccion_srv"] = input_direccion.value.strip()
        config["mi_nombre"] = input_mi_nombre.value.strip()
        config["mi_numero"] = input_mi_numero.value.strip()
        config["destino"] = input_destino.value.strip()
        guardar_config()

        if tarea_red and not tarea_red.done():
            tarea_red.cancel()
        if ws_conexion:
            try:
                await ws_conexion.close()
            except Exception:
                pass
            ws_conexion = None

        tarea_red = page.run_task(bucle_red, construir_url())

    btn_conectar = ft.FilledButton(
        "Conectar",
        icon=ft.Icons.CHECK,
        on_click=conectar_servidor,
        style=ft.ButtonStyle(
            bgcolor="#00A884",
            color=ft.Colors.WHITE,
            shape=ft.RoundedRectangleBorder(radius=20),
        ),
    )

    panel_perfil = ft.Container(
        content=ft.Column(
            [
                ft.Row([txt_mi_estado_red], alignment=ft.MainAxisAlignment.CENTER),
                selector_modo,
                input_direccion,
                ft.Row([input_mi_nombre, input_mi_numero], spacing=8),
                ft.Row([btn_conectar], alignment=ft.MainAxisAlignment.CENTER),
            ],
            spacing=8,
        ),
        padding=12,
        bgcolor="#182229",
        visible=True,
    )

    # --- HISTORIAL DE TRANSMISIONES (CENTRO TIPO CHAT) ---
    historial_chat = ft.ListView(
        expand=True,
        spacing=8,
        padding=12,
        auto_scroll=True,
    )
    def borrar_burbuja(fila_burbuja):
        if fila_burbuja in historial_chat.controls:
            historial_chat.controls.remove(fila_burbuja)
            page.update()

    def agregar_burbuja(texto, es_propio=True):
        hora = datetime.now().strftime("%H:%M")
        fila_burbuja = ft.Row(
            alignment=ft.MainAxisAlignment.END if es_propio else ft.MainAxisAlignment.START,
        )
        btn_eliminar = ft.IconButton(
            icon=ft.Icons.CLOSE,
            icon_size=14,
            icon_color="#8696A0",
            tooltip="Borrar mensaje",
            padding=0,
            width=20,
            height=20,
            on_click=lambda e: borrar_burbuja(fila_burbuja),
        )
        fila_burbuja.controls.append(
            ft.Container(
                content=ft.Row(
                    [
                        ft.Icon(
                            ft.Icons.MIC if es_propio else ft.Icons.VOLUME_UP,
                            size=16,
                            color="#00A884" if es_propio else "#53BDEB",
                        ),
                        ft.Text(texto, size=13, color=ft.Colors.WHITE),
                        ft.Text(hora, size=10, color="#8696A0"),
                        btn_eliminar,
                    ],
                    spacing=6,
                    tight=True,
                ),
                bgcolor="#005C4B" if es_propio else "#1F2C34",
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                border_radius=14,
            )
        )
        historial_chat.controls.append(fila_burbuja)
        if len(historial_chat.controls) > 40:
            historial_chat.controls.pop(0)
        page.update()

    # --- BARRA INFERIOR ESTILO WHATSAPP CON BOTÓN PEQUEÑO ---
    async def consultar_destino(e=None):
        dest = input_destino.value.strip()
        if not dest:
            return
        config["destino"] = dest
        guardar_config()
        if ws_conexion:
            await ws_conexion.send(json.dumps({"accion": "consultar", "destino": dest}))

    input_destino = ft.TextField(
        value=destino_guardado,
        hint_text="N° destino (000 = Todos)",
        text_size=15,
        keyboard_type=ft.KeyboardType.NUMBER,
        border=ft.InputBorder.NONE,
        dense=True,
        expand=True,
        on_submit=consultar_destino,
    )

    capsula_destino = ft.Container(
        content=ft.Row(
            [
                ft.IconButton(
                    icon=ft.Icons.SEARCH,
                    icon_color="#8696A0",
                    icon_size=20,
                    tooltip="Buscar en directorio",
                    on_click=abrir_directorio,
                ),
                input_destino,
                ft.IconButton(
                    icon=ft.Icons.CHECK_CIRCLE_OUTLINE,
                    icon_color="#00A884",
                    icon_size=20,
                    tooltip="Verificar extensión",
                    on_click=consultar_destino,
                ),
            ],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor="#1F2C34",
        border_radius=26,
        padding=ft.Padding.symmetric(horizontal=4, vertical=2),
        expand=True,
    )

    icono_ptt = ft.Icon(ft.Icons.MIC, size=24, color=ft.Colors.WHITE)

    boton_ptt = ft.Container(
        content=icono_ptt,
        width=52,
        height=52,
        border_radius=26,
        bgcolor="#00A884",
        alignment=ft.Alignment.CENTER,
        shadow=ft.BoxShadow(blur_radius=8, color="#55000000"),
    )

    def actualizar_ui_libre():
        boton_ptt.bgcolor = "#00A884"
        boton_ptt.width = 52
        boton_ptt.height = 52
        boton_ptt.border_radius = 26
        icono_ptt.name = ft.Icons.MIC
        page.update()

    def actualizar_ui_ocupado(quien="Compañero"):
        boton_ptt.bgcolor = ft.Colors.AMBER_700
        icono_ptt.name = ft.Icons.VOLUME_UP
        txt_subtitulo_destino.value = f"⏳ {quien} hablando..."
        txt_subtitulo_destino.color = ft.Colors.AMBER_400
        page.update()

    def construir_url():
        dir_limpia = (
            input_direccion.value.strip()
            .replace("ws://", "")
            .replace("wss://", "")
            .replace("http://", "")
            .replace("https://", "")
        )
        if selector_modo.value == "local":
            if ":" not in dir_limpia:
                dir_limpia += ":8765"
            return f"ws://{dir_limpia}"
        return f"wss://{dir_limpia}"
    async def bucle_red(url_objetivo):
        nonlocal ws_conexion, canal_ocupado, usuarios_en_linea
        while True:
            try:
                txt_mi_estado_red.value = "🟡 Conectando..."
                txt_mi_estado_red.color = ft.Colors.AMBER_400
                txt_subtitulo_destino.value = "Conectando al servidor..."
                txt_subtitulo_destino.color = ft.Colors.AMBER_400
                page.update()

                async with websockets.connect(url_objetivo, max_size=5_000_000) as ws:
                    ws_conexion = ws
                    mi_num = input_mi_numero.value.strip()
                    mi_nom = input_mi_nombre.value.strip() or "Operario"

                    await ws.send(json.dumps({
                        "accion": "registrar",
                        "numero": mi_num,
                        "nombre": mi_nom,
                    }))

                    txt_mi_estado_red.value = f"🟢 Conectado: #{mi_num} ({mi_nom})"
                    txt_mi_estado_red.color = "#00A884"
                    panel_perfil.visible = False
                    actualizar_ui_libre()
                    await consultar_destino()

                    async for mensaje in ws:
                        if isinstance(mensaje, str):
                            datos = json.loads(mensaje)
                            tipo = datos.get("tipo")

                            if tipo == "lista_usuarios":
                                usuarios_en_linea = datos.get("usuarios", [])
                                renderizar_lista_directorio(input_buscador.value)

                            elif tipo == "info_destino":
                                dest = datos.get("destino", "")
                                nom = datos.get("nombre", "Desconocido")
                                est = datos.get("estado")
                                txt_nombre_destino.value = f"{nom} (#{dest})" if dest != "000" else nom
                                avatar_destino.content = ft.Icon(
                                    ft.Icons.CAMPAIGN if dest == "000" else ft.Icons.PERSON,
                                    color=ft.Colors.WHITE,
                                    size=22,
                                )
                                if est == "disponible":
                                    txt_subtitulo_destino.value = "🟢 En línea"
                                    txt_subtitulo_destino.color = "#00A884"
                                elif est == "ocupado":
                                    txt_subtitulo_destino.value = "🟡 Ocupado hablando"
                                    txt_subtitulo_destino.color = ft.Colors.AMBER_400
                                else:
                                    txt_subtitulo_destino.value = "🔴 Desconectado"
                                    txt_subtitulo_destino.color = ft.Colors.RED_400
                                page.update()

                            elif tipo == "llamada_entrante":
                                estado = datos.get("estado")
                                if estado == "ocupado":
                                    canal_ocupado = True
                                    origen = datos.get("origen", "")
                                    nom = datos.get("nombre", "Compañero")
                                    if origen:
                                        input_destino.value = origen
                                        txt_nombre_destino.value = f"{nom} (#{origen})"
                                    actualizar_ui_ocupado(nom)
                                elif estado == "libre":
                                    canal_ocupado = False
                                    if not grabando:
                                        txt_subtitulo_destino.value = "🟢 En línea"
                                        txt_subtitulo_destino.color = "#00A884"
                                        actualizar_ui_libre()

                            elif tipo == "audio_entrante":
                                origen = datos.get("origen", "")
                                nom = datos.get("nombre", "Compañero")
                                if origen:
                                    input_destino.value = origen
                                    txt_nombre_destino.value = f"{nom} (#{origen})"
                                agregar_burbuja(f"Audio de {nom} (#{origen})", es_propio=False)

                        elif isinstance(mensaje, bytes):
                            archivo_rx = os.path.join(temp_dir, f"rx_{int(time.time() * 1000)}.m4a")
                            with open(archivo_rx, "wb") as f:
                                f.write(mensaje)

                            txt_subtitulo_destino.value = "🔊 Reproduciendo audio..."
                            txt_subtitulo_destino.color = "#53BDEB"
                            page.update()

                            player.src = archivo_rx
                            player.update()
                            await player.play()
                            canal_ocupado = False
                            if not grabando:
                                txt_subtitulo_destino.value = "🟢 En línea"
                                txt_subtitulo_destino.color = "#00A884"
                                actualizar_ui_libre()

            except asyncio.CancelledError:
                break
            except Exception:
                ws_conexion = None
                boton_ptt.bgcolor = ft.Colors.GREY_700
                txt_mi_estado_red.value = "🔴 Sin conexión — Reintentando..."
                txt_mi_estado_red.color = ft.Colors.RED_400
                txt_subtitulo_destino.value = "Sin conexión — Reintentando..."
                txt_subtitulo_destino.color = ft.Colors.RED_400
                page.update()
                await asyncio.sleep(3)

    async def iniciar_transmision(e):
        nonlocal grabando
        dest = input_destino.value.strip()
        if grabando or canal_ocupado or not ws_conexion or not dest:
            return

        if not await recorder.has_permission():
            txt_subtitulo_destino.value = "⚠️ Permiso de micrófono denegado"
            txt_subtitulo_destino.color = ft.Colors.AMBER_400
            page.update()
            return

        try:
            grabando = True
            await ws_conexion.send(json.dumps({"accion": "ocupar", "destino": dest}))

            boton_ptt.bgcolor = ft.Colors.RED_600
            boton_ptt.width = 60
            boton_ptt.height = 60
            boton_ptt.border_radius = 30
            icono_ptt.name = ft.Icons.GRAPHIC_EQ
            txt_subtitulo_destino.value = f"🔴 Grabando para #{dest}..."
            txt_subtitulo_destino.color = ft.Colors.RED_400
            page.update()

            await recorder.start_recording(ruta_salida)
        except Exception:
            grabando = False
            await ws_conexion.send(json.dumps({"accion": "liberar", "destino": dest}))
            actualizar_ui_libre()

    async def detener_transmision(e):
        nonlocal grabando
        if not grabando:
            return

        grabando = False
        dest = input_destino.value.strip()
        ruta_guardada = None

        try:
            ruta_guardada = await recorder.stop_recording()
        except Exception:
            ruta_guardada = None

        ruta_final = ruta_guardada or ruta_salida

        if ws_conexion and ruta_guardada and os.path.exists(ruta_final):
            with open(ruta_final, "rb") as f:
                audio_bytes = f.read()
            if len(audio_bytes) > 100:
                await ws_conexion.send(audio_bytes)
                agregar_burbuja(f"Audio enviado a #{dest}", es_propio=True)
            else:
                await ws_conexion.send(json.dumps({"accion": "liberar", "destino": dest}))
        elif ws_conexion:
            await ws_conexion.send(json.dumps({"accion": "liberar", "destino": dest}))

        txt_subtitulo_destino.value = "🟢 En línea"
        txt_subtitulo_destino.color = "#00A884"
        actualizar_ui_libre()

    area_ptt = ft.GestureDetector(
        content=boton_ptt,
        on_tap_down=iniciar_transmision,
        on_tap_up=detener_transmision,
        on_pan_end=detener_transmision,
    )

    barra_inferior = ft.Container(
        content=ft.Row(
            [capsula_destino, area_ptt],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.Padding.symmetric(horizontal=8, vertical=6),
        bgcolor="#0B141A",
    )

    layout_principal = ft.SafeArea(
        content=ft.Column(
            [
                header_chat,
                panel_perfil,
                historial_chat,
                barra_inferior,
            ],
            spacing=0,
            expand=True,
        ),
        expand=True,
    )

    page.add(layout_principal)
    await conectar_servidor()

ft.run(main)
