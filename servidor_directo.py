import asyncio
import json
import os
import websockets

# Agenda activa: { "101": {"ws": websocket, "nombre": "Carlos", "ocupado": False} }
usuarios = {}
# Registro de a quién le está hablando cada remitente: { "101": "102" }
destinos_activos = {}

async def enviar_json(ws, datos):
    try:
        await ws.send(json.dumps(datos))
    except Exception:
        pass

async def manejar_cliente(ws):
    mi_numero = None
    try:
        async for mensaje in ws:
            if isinstance(mensaje, str):
                datos = json.loads(mensaje)
                accion = datos.get("accion")

                if accion == "registrar":
                    nuevo_num = str(datos.get("numero", "")).strip()
                    nombre = str(datos.get("nombre", "Operario")).strip() or "Operario"

                    if mi_numero and mi_numero in usuarios and usuarios[mi_numero]["ws"] == ws:
                        del usuarios[mi_numero]

                    mi_numero = nuevo_num
                    usuarios[mi_numero] = {
                        "ws": ws,
                        "nombre": nombre,
                        "ocupado": False,
                    }
                    print(f"[+] Conectado: #{mi_numero} ({nombre})")
                    await enviar_json(ws, {"tipo": "registrado", "numero": mi_numero})

                elif accion == "consultar":
                    destino = str(datos.get("destino", "")).strip()
                    if destino == "000":
                        await enviar_json(ws, {
                            "tipo": "info_destino",
                            "destino": "000",
                            "nombre": "📢 TODA LA BODEGA (General)",
                            "estado": "disponible",
                        })
                    elif destino in usuarios:
                        info = usuarios[destino]
                        estado = "ocupado" if info["ocupado"] else "disponible"
                        await enviar_json(ws, {
                            "tipo": "info_destino",
                            "destino": destino,
                            "nombre": info["nombre"],
                            "estado": estado,
                        })
                    else:
                        await enviar_json(ws, {
                            "tipo": "info_destino",
                            "destino": destino,
                            "nombre": "Desconocido / Sin conexión",
                            "estado": "desconectado",
                        })

                elif accion == "ocupar":
                    destino = str(datos.get("destino", "")).strip()
                    if not mi_numero or mi_numero not in usuarios:
                        continue

                    destinos_activos[mi_numero] = destino
                    usuarios[mi_numero]["ocupado"] = True
                    mi_nombre = usuarios[mi_numero]["nombre"]

                    if destino == "000":
                        for num, info in list(usuarios.items()):
                            if num != mi_numero:
                                await enviar_json(info["ws"], {
                                    "tipo": "llamada_entrante",
                                    "estado": "ocupado",
                                    "origen": mi_numero,
                                    "nombre": f"{mi_nombre} (General)",
                                })
                    elif destino in usuarios:
                        await enviar_json(usuarios[destino]["ws"], {
                            "tipo": "llamada_entrante",
                            "estado": "ocupado",
                            "origen": mi_numero,
                            "nombre": mi_nombre,
                        })

                elif accion == "liberar":
                    destino = destinos_activos.pop(mi_numero, str(datos.get("destino", "")).strip())
                    if mi_numero in usuarios:
                        usuarios[mi_numero]["ocupado"] = False

                    if destino == "000":
                        for num, info in list(usuarios.items()):
                            if num != mi_numero:
                                await enviar_json(info["ws"], {"tipo": "llamada_entrante", "estado": "libre"})
                    elif destino in usuarios:
                        await enviar_json(usuarios[destino]["ws"], {"tipo": "llamada_entrante", "estado": "libre"})

            elif isinstance(mensaje, bytes):
                if not mi_numero or mi_numero not in usuarios:
                    continue

                destino = destinos_activos.pop(mi_numero, None)
                usuarios[mi_numero]["ocupado"] = False
                mi_nombre = usuarios[mi_numero]["nombre"]

                if destino == "000":
                    for num, info in list(usuarios.items()):
                        if num != mi_numero:
                            await enviar_json(info["ws"], {
                                "tipo": "audio_entrante",
                                "origen": mi_numero,
                                "nombre": f"{mi_nombre} (General)",
                            })
                            try:
                                await info["ws"].send(mensaje)
                            except Exception:
                                pass
                elif destino and destino in usuarios:
                    ws_dest = usuarios[destino]["ws"]
                    await enviar_json(ws_dest, {
                        "tipo": "audio_entrante",
                        "origen": mi_numero,
                        "nombre": mi_nombre,
                    })
                    try:
                        await ws_dest.send(mensaje)
                    except Exception:
                        pass

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        if mi_numero and mi_numero in usuarios and usuarios[mi_numero]["ws"] == ws:
            print(f"[-] Desconectado: #{mi_numero}")
            del usuarios[mi_numero]
            destinos_activos.pop(mi_numero, None)

async def main():
    puerto = int(os.environ.get("PORT", 8765))
    print(f"Servidor RadioDirecto iniciado en puerto {puerto}...")
    async with websockets.serve(manejar_cliente, "0.0.0.0", puerto, max_size=5_000_000):
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())
