"""
Catálogo de ejercicios a partir de la API Free Exercise DB.

Free Exercise DB (https://github.com/yuhonas/free-exercise-db) es una base de
datos abierta de más de 800 ejercicios. Sus datos e imágenes son de DOMINIO
PÚBLICO (licencia Unlicense): se pueden usar, modificar y distribuir gratis,
también en proyectos comerciales, sin pedir permiso.

Se consulta por HTTP, sin clave:
  - Datos:    GET {API}/dist/exercises.json   (lista JSON de ejercicios)
  - Imágenes: GET {API}/exercises/<id>/0.jpg  (posición inicial)
              GET {API}/exercises/<id>/1.jpg  (posición final)

Los textos de la API están en inglés. Por eso los nombres, descripciones, pasos,
material y nivel en español están en app/data/ejercicios_es.json (traducidos a
mano a partir de la API y revisados); de la API se toman las imágenes, y el
material y el nivel si faltan en ese archivo.

Con las dos fotos de cada ejercicio se crea un GIF animado que alterna la
posición inicial y la final: así se ve cómo se hace el movimiento. Los GIF se
guardan en backend/media/ejercicios/ y FastAPI los sirve en /media (app/main.py).
"""

import io
import json
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app import models

API = "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main"

BACKEND = Path(__file__).resolve().parents[2]
TRADUCCIONES = BACKEND / "app" / "data" / "ejercicios_es.json"
CARPETA_GIF = BACKEND / "media" / "ejercicios"

# Traducción de los valores de la API
MATERIAL = {
    "barbell": "barra",
    "dumbbell": "mancuernas",
    "body only": "peso corporal",
    "cable": "polea",
    "machine": "máquina",
    "kettlebells": "pesa rusa",
    "bands": "bandas elásticas",
    "e-z curl bar": "barra Z",
    "medicine ball": "balón medicinal",
    "exercise ball": "fitball",
    "foam roll": "rodillo",
    "other": "otro",
}
NIVEL = {"beginner": "principiante", "intermediate": "intermedio", "expert": "avanzado"}


def cargar_traducciones() -> list[dict]:
    """Ejercicios en español (id de la API, nombre, grupo, descripción y pasos)."""
    return json.loads(TRADUCCIONES.read_text(encoding="utf-8"))


def ruta_gif(source_id: str) -> str:
    """Ruta pública del GIF, la que se guarda en la base de datos."""
    return f"/media/ejercicios/{source_id}.gif"


def descargar_catalogo(cliente: httpx.Client) -> dict[str, dict]:
    """Descarga todos los ejercicios de la API y los devuelve por su id."""
    respuesta = cliente.get(f"{API}/dist/exercises.json")
    respuesta.raise_for_status()
    return {ejercicio["id"]: ejercicio for ejercicio in respuesta.json()}


def ruta_miniatura(source_id: str) -> str:
    """Ruta pública de la miniatura JPG (primera posición), la que usan las listas."""
    return f"/media/ejercicios/{source_id}.jpg"


# Fotogramas intermedios entre las dos posiciones. Con solo dos fotos el GIF "salta"
# de una a otra y no parece un movimiento; mezclándolas poco a poco se ve la transición.
PASOS_TRANSICION = 4
PAUSA_POSICION = 650  # ms que se queda quieto en cada posición
DURACION_PASO = 90  # ms de cada fotograma intermedio


def crear_gif(cliente: httpx.Client, source_id: str, imagenes: list[str]) -> Path:
    """
    Descarga las fotos del ejercicio y crea:
      - un GIF animado que va de la posición inicial a la final y vuelve, con
        fotogramas intermedios (fundido) para que el movimiento se vea fluido;
      - una miniatura JPG ligera para las listas (pintar muchos GIF a la vez es lento).
    """
    from PIL import Image  # solo hace falta al importar, no para arrancar la API

    fotos = []
    for imagen in imagenes[:2]:
        respuesta = cliente.get(f"{API}/exercises/{imagen}")
        respuesta.raise_for_status()
        foto = Image.open(io.BytesIO(respuesta.content)).convert("RGB")
        foto.thumbnail((400, 400))  # tamaño suficiente para el móvil y ligero
        fotos.append(foto)
    inicio, final = fotos[0], fotos[1].resize(fotos[0].size)

    # Ida: inicio → final; vuelta: final → inicio. Cada extremo con su pausa
    mezclas = [i / (PASOS_TRANSICION + 1) for i in range(1, PASOS_TRANSICION + 1)]
    secuencia = (
        [(inicio, PAUSA_POSICION)]
        + [(Image.blend(inicio, final, a), DURACION_PASO) for a in mezclas]
        + [(final, PAUSA_POSICION)]
        + [(Image.blend(final, inicio, a), DURACION_PASO) for a in mezclas]
    )
    # Una sola paleta para todos los fotogramas: evita parpadeos de color entre ellos
    paleta = inicio.quantize(colors=96, method=Image.Quantize.MEDIANCUT)
    fotogramas = [f.quantize(palette=paleta, dither=Image.Dither.NONE) for f, _ in secuencia]

    CARPETA_GIF.mkdir(parents=True, exist_ok=True)
    destino = CARPETA_GIF / f"{source_id}.gif"
    fotogramas[0].save(
        destino,
        save_all=True,
        append_images=fotogramas[1:],
        duration=[d for _, d in secuencia],
        loop=0,  # 0 = repetir siempre
        optimize=True,
    )
    inicio.save(CARPETA_GIF / f"{source_id}.jpg", quality=82, optimize=True)
    return destino


def _guardar(db: Session, datos: dict, extra: dict) -> bool:
    """
    Crea o actualiza un ejercicio con los datos en español.
    extra = campos que vienen de la API; solo se usan si traen valor.
    Devuelve True si el ejercicio era nuevo.
    """
    ejercicio = (
        db.query(models.Exercise).filter(models.Exercise.source_id == datos["id"]).first()
        # Ejercicios creados antes de usar la API: se reconocen por el nombre
        or db.query(models.Exercise).filter(models.Exercise.name == datos["nombre"]).first()
    )
    nuevo = ejercicio is None
    if nuevo:
        ejercicio = models.Exercise()
        db.add(ejercicio)

    ejercicio.name = datos["nombre"]
    ejercicio.muscle_group = datos["grupo"]
    ejercicio.description = datos["descripcion"]
    ejercicio.instructions = "\n".join(datos["pasos"])
    ejercicio.source_id = datos["id"]
    ejercicio.equipment = datos.get("material")
    ejercicio.level = datos.get("nivel")
    for campo, valor in extra.items():
        if valor is not None:
            setattr(ejercicio, campo, valor)
    return nuevo


def cargar_sin_conexion(db: Session) -> int:
    """
    Carga el catálogo en español sin llamar a la API (lo usa seed_demo.py).
    Si el GIF de un ejercicio ya está en media/ejercicios, se enlaza.
    Devuelve cuántos ejercicios se han creado.
    """
    creados = 0
    for datos in cargar_traducciones():
        gif = CARPETA_GIF / f"{datos['id']}.gif"
        extra = {"gif_url": ruta_gif(datos["id"]) if gif.exists() else None}
        creados += _guardar(db, datos, extra)
    db.commit()
    return creados


def sincronizar(db: Session, regenerar_gifs: bool = False) -> dict:
    """
    Actualiza el catálogo con la API: material, nivel e imágenes.
    Los GIF que ya existen no se vuelven a descargar, salvo con regenerar_gifs=True.
    Lanza httpx.HTTPError si no hay conexión con la API.
    """
    resumen = {"creados": 0, "actualizados": 0, "gifs_nuevos": 0, "no_encontrados": []}

    with httpx.Client(timeout=30, follow_redirects=True) as cliente:
        catalogo = descargar_catalogo(cliente)

        for datos in cargar_traducciones():
            original = catalogo.get(datos["id"])
            if original is None:
                resumen["no_encontrados"].append(datos["id"])
                continue

            gif = CARPETA_GIF / f"{datos['id']}.gif"
            if (regenerar_gifs or not gif.exists()) and len(original["images"]) >= 2:
                crear_gif(cliente, datos["id"], original["images"])
                resumen["gifs_nuevos"] += 1

            extra = {"gif_url": ruta_gif(datos["id"]) if gif.exists() else None}
            # Material y nivel: los del archivo en español; si faltan, los de la API traducidos
            if not datos.get("material"):
                extra["equipment"] = MATERIAL.get(original.get("equipment") or "")
            if not datos.get("nivel"):
                extra["level"] = NIVEL.get(original.get("level") or "")
            if _guardar(db, datos, extra):
                resumen["creados"] += 1
            else:
                resumen["actualizados"] += 1

    db.commit()
    return resumen
