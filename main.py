import asyncio
import json
import os
import time
import flet as ft
import flet_audio as fta
import flet_audio_recorder as ftr
import websockets

async def main(page: ft.Page):
    page.title = "RadioDirecto"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#121417"
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    page.padding = 16
    page.scroll = ft.ScrollMode.AUTO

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
    mi_nombre_guardado = config.get("mi_nombre", "Bodega 1")
    mi_numero_guardado = config.get("mi_numero", "101")
    destino_guardado = config.get("destino", "102")

    grabando = False
    canal_ocupado = False
    ws_conexion = None
    tarea_red = None

    recorder = ftr.AudioRecorder()
    player = fta.Audio(autoplay=False)
    page.services.extend([recorder, player])

    txt_conexion = ft.Text("⚪ Sin conectar", size=13, color=ft.Colors.GREY_400)

    # --- PANEL DE CONEXIÓN Y MI IDENTIDAD ---
    def al_cambiar_modo(e):
        if selector_modo.value == "local":
            input_direccion.label = "IP Local (ej. 192.168.0.4:8765)"
        else:
            input_direccion.label = "URL Nube / Túnel (sin https://)"
        page.update()

    selector_modo = ft.RadioGroup(
        value=modo_guardado,
        on_change=al_cambiar_modo,
        content=ft.Row(
            [
                ft.Radio(value="local", label="Local (Wi-Fi)"),
                ft.Radio(value="distancia", label="A distancia"),
            ],
            alignment=ft.MainAxisAlignment.CENTER,
        ),
    )

    input_direccion = ft.TextField(
        value=direccion_guardada,
        label="IP Local (ej. 192.168.0.4:8765)" if modo_guardado == "local" else "URL Nube / Túnel (sin https://)",
        width=290,
        text_size=13,
        dense=True,
    )

    input_mi_nombre = ft.TextField(
        value=mi_nombre_guardado,
        label="Mi Nombre / Puesto",
        width=185,
        text_size=14,
        dense=True,
    )

    input_mi_numero = ft.TextField(
        value=mi_numero_guardado,
        label="Mi N°",
        width=95,
        text_size=14,
        keyboard_type=ft.KeyboardType.NUMBER,
        dense=True,
    )

    # --- PANEL DEL DESTINATARIO (NOMBRE ARRIBA DEL NÚMERO) ---
    txt_nombre_destino = ft.Text(
        "👤 Sin verificar",
        size=20,
        weight=ft.FontWeight.BOLD,
        color=ft.Colors.CYAN_400,
        text_align=ft.TextAlign.CENTER,
    )

    txt_estado_destino = ft.Text(
        "Presiona la lupa para verificar si está en línea",
        size=12,
        color=ft.Colors.GREY_400,
    )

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
        label="Marcar a N° (000 = Todos)",
        width=200,
        text_size=18,
        text_align=ft.TextAlign.CENTER,
        keyboard_type=ft.KeyboardType.NUMBER,
        dense=True,
        on_submit=consultar_destino,
    )

    btn_buscar = ft.IconButton(
        icon=ft.Icons.SEARCH,
        icon_color=ft.Colors.CYAN_400,
        tooltip="Verificar número",
        on_click=consultar_destino,
    )

    panel_destino = ft.Container(
        content=ft.Column(
            [
                txt_nombre_destino,
                ft.Row([input_destino, btn_buscar], alignment=ft.MainAxisAlignment.CENTER),
                txt_estado_destino,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=6,
        ),
        padding=12,
        border_radius=12,
        bgcolor="#1C2026",
        width=310,
    )

    # --- BOTÓN PTT ---
    icono_ptt = ft.Icon(ft.Icons.MIC, size=60, color=ft.Colors.WHITE)
    texto_ptt = ft.Text(
        "MANTENER\nPARA HABLAR",
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.BOLD,
        size=13,
        color=ft.Colors.WHITE,
    )

    boton_ptt = ft.Container(
        content=ft.Column(
            [icono_ptt, texto_ptt],
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        width=185,
        height=185,
        border_radius=95,
        bgcolor=ft.Colors.GREY_800,
        alignment=ft.Alignment.CENTER,
        shadow=ft.BoxShadow(blur_radius=20, color="#8A000000"),
    )

    txt_estado = ft.Text(
        "Conéctate para iniciar",
        size=13,
        color=ft.Colors.GREY_400,
        text_align=ft.TextAlign.CENTER,
    )

    def actualizar_ui_libre():
        boton_ptt.bgcolor = ft.Colors.GREEN_700
        icono_ptt.name = ft.Icons.MIC
        texto_ptt.value = "MANTENER\nPARA HABLAR"
        txt_estado.value = "Listo — Mantén presionado para transmitir"
        txt_estado.color = ft.Colors.GREY_400
        page.update()

    def actualizar_ui_ocupado(quien="Un compañero"):
        boton_ptt.bgcolor = ft.Colors.AMBER_800
        icono_ptt.name = ft.Icons.VOLUME_UP
        texto_ptt.value = "RECIBIENDO"
        txt_estado.value = f"⏳ {quien} te está hablando..."
        txt_estado.color = ft.Colors.AMBER_400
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
        nonlocal ws_conexion, canal_ocupado
        while True:
            try:
                txt_conexion.value = "🟡 Conectando..."
                txt_conexion.color = ft.Colors.AMBER_400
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

                    txt_conexion.value = f"🟢 En línea como #{mi_num} ({mi_nom})"
                    txt_conexion.color = ft.Colors.GREEN_400
                    actualizar_ui_libre()
                    await consultar_destino()

                    async for mensaje in ws:
                        if isinstance(mensaje, str):
                            datos = json.loads(mensaje)
                            tipo = datos.get("tipo")

                            if tipo == "info_destino":
                                nom = datos.get("nombre", "Desconocido")
                                est = datos.get("estado")
                                txt_nombre_destino.value = f"👤 {nom}"
                                if est == "disponible":
                                    txt_estado_destino.value = "🟢 Disponible en línea"
                                    txt_estado_destino.color = ft.Colors.GREEN_400
                                elif est == "ocupado":
                                    txt_estado_destino.value = "🟡 Ocupado hablando"
                                    txt_estado_destino.color = ft.Colors.AMBER_400
                                else:
                                    txt_estado_destino.value = "🔴 Desconectado"
                                    txt_estado_destino.color = ft.Colors.RED_400
                                page.update()

                            elif tipo == "llamada_entrante":
                                estado = datos.get("estado")
                                if estado == "ocupado":
                                    canal_ocupado = True
                                    origen = datos.get("origen", "")
                                    nom = datos.get("nombre", "Compañero")
                                    # Auto-apunta el marcador a quien llama para respuesta rápida
                                    if origen:
                                        input_destino.value = origen
                                        txt_nombre_destino.value = f"👤 {nom}"
                                        txt_estado_destino.value = "🟢 Llamada entrante"
                                        txt_estado_destino.color = ft.Colors.GREEN_400
                                    actualizar_ui_ocupado(f"{nom} (#{origen})")
                                elif estado == "libre":
                                    canal_ocupado = False
                                    if not grabando:
                                        actualizar_ui_libre()

                            elif tipo == "audio_entrante":
                                origen = datos.get("origen", "")
                                nom = datos.get("nombre", "Compañero")
                                if origen:
                                    input_destino.value = origen
                                    txt_nombre_destino.value = f"👤 {nom}"
                                page.update()

                        elif isinstance(mensaje, bytes):
                            archivo_rx = os.path.join(temp_dir, f"rx_{int(time.time() * 1000)}.m4a")
                            with open(archivo_rx, "wb") as f:
                                f.write(mensaje)

                            txt_estado.value = "🔊 Escuchando..."
                            txt_estado.color = ft.Colors.CYAN_400
                            page.update()

                            player.src = archivo_rx
                            player.update()
                            await player.play()
                            canal_ocupado = False
                            if not grabando:
                                actualizar_ui_libre()

            except asyncio.CancelledError:
                break
            except Exception:
                ws_conexion = None
                boton_ptt.bgcolor = ft.Colors.GREY_800
                txt_conexion.value = "🔴 Sin conexión — Reintentando..."
                txt_conexion.color = ft.Colors.RED_400
                page.update()
                await asyncio.sleep(3)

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

    btn_conectar = ft.Button(
        "Conectar / Guardar Perfil",
        icon=ft.Icons.WIFI_TETHERING,
        on_click=conectar_servidor,
    )

    panel_perfil = ft.Container(
        content=ft.Column(
            [
                selector_modo,
                input_direccion,
                ft.Row([input_mi_nombre, input_mi_numero], alignment=ft.MainAxisAlignment.CENTER),
                btn_conectar,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8,
        ),
        padding=10,
        border_radius=12,
        bgcolor="#1C2026",
        width=310,
    )
    async def iniciar_transmision(e):
        nonlocal grabando
        dest = input_destino.value.strip()
        if grabando or canal_ocupado or not ws_conexion or not dest:
            return

        if not await recorder.has_permission():
            txt_estado.value = "⚠️ Permiso de micrófono denegado"
            txt_estado.color = ft.Colors.AMBER_400
            page.update()
            return

        try:
            grabando = True
            await ws_conexion.send(json.dumps({"accion": "ocupar", "destino": dest}))

            boton_ptt.bgcolor = ft.Colors.RED_600
            icono_ptt.name = ft.Icons.GRAPHIC_EQ
            texto_ptt.value = "HABLANDO..."
            txt_estado.value = f"🔴 Transmitiendo a #{dest}..."
            txt_estado.color = ft.Colors.RED_400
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
            # Ocurre si se soltó el botón demasiado rápido sin muestras de audio
            ruta_guardada = None

        ruta_final = ruta_guardada or ruta_salida

        if ws_conexion and ruta_guardada and os.path.exists(ruta_final):
            with open(ruta_final, "rb") as f:
                audio_bytes = f.read()
            if len(audio_bytes) > 100:
                await ws_conexion.send(audio_bytes)
            else:
                await ws_conexion.send(json.dumps({"accion": "liberar", "destino": dest}))
        elif ws_conexion:
            await ws_conexion.send(json.dumps({"accion": "liberar", "destino": dest}))

        actualizar_ui_libre()
    area_ptt = ft.GestureDetector(
        content=boton_ptt,
        on_tap_down=iniciar_transmision,
        on_tap_up=detener_transmision,
        on_pan_end=detener_transmision,
    )

    page.add(
        txt_conexion,
        panel_perfil,
        panel_destino,
        area_ptt,
        txt_estado,
    )

    await conectar_servidor()

ft.run(main)
