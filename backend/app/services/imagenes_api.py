"""
Imágenes de los alimentos básicos: API de TheMealDB y fotos de Wikimedia Commons.

TheMealDB (https://www.themealdb.com) es una base de datos de recetas con una lista
de casi 1000 ingredientes, cada uno con una foto de estudio sobre fondo transparente
(arroz, pechuga de pollo, plátano...). Es gratuita para proyectos educativos y la
clave de pruebas "1" no hace falta pedirla.

¿Por qué no usar las fotos de Open Food Facts para todo? Porque son fotos de
ENVASES de una marca concreta: para «Arroz blanco cocido» o «Plátano» queremos ver
el alimento, no un paquete. Así que:
  - alimentos básicos (app/data/alimentos_base.json) → foto del ingrediente de TheMealDB
  - productos de supermercado (Open Food Facts)      → foto del envase

Rutas que se usan, sin clave:
  - Lista de ingredientes: GET {API}/api/json/v1/1/list.php?i=list
  - Foto de un ingrediente: GET {API}/images/ingredients/<Nombre>-Medium.png (350 × 350)

Las fotos se descargan UNA vez, se reducen a 300 px en formato WebP (unos 15 KB en
vez de 120 KB: la app carga mucho más rápido) y se guardan en backend/media/alimentos/,
que FastAPI sirve en /media (app/main.py). Así la app no depende de TheMealDB.

Segunda fuente: Wikimedia Commons. Muchas fotos de TheMealDB de alimentos «de
despensa» (arroz, avena, legumbres, yogures, miel...) son paquetes de una marca.
Para esos 23 alimentos se eligieron a mano fotos libres de Wikimedia Commons (CC0,
dominio público, CC BY o CC BY-SA), recortadas en círculo para que encajen con las
demás. Vienen incluidas en media/alimentos/ y su autor y licencia están en el
campo "commons" de alimentos_base.json y en media/alimentos/CREDITOS.md.
"""

import io
import json
import re
import time
import unicodedata
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app import models

API = "https://www.themealdb.com"
BACKEND = Path(__file__).resolve().parents[2]
BASICOS = BACKEND / "app" / "data" / "alimentos_base.json"
CARPETA = BACKEND / "media" / "alimentos"

DURACION_CACHE = 3600  # la lista de ingredientes casi nunca cambia
_lista: tuple[float, list[str]] | None = None


def cargar_basicos() -> list[dict]:
    """
    Alimentos básicos: nombre, categoría, nutrientes por 100 g y foto. La foto es
    "imagen" (ingrediente de TheMealDB, en inglés) o "commons" (foto incluida).
    """
    return json.loads(BASICOS.read_text(encoding="utf-8"))


def clave_foto(basico: dict) -> str:
    """Nombre del que sale el archivo de la foto: el ingrediente de TheMealDB o el alimento."""
    return basico["imagen"] or basico["nombre"]


def slug(texto: str) -> str:
    """'Brown Rice' → 'brown-rice' (nombre de archivo sin espacios ni tildes)."""
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", sin_tildes.lower()).strip("-")


def ruta_imagen(ingrediente: str) -> str:
    """Ruta pública de la foto guardada, la que va en Food.image_url."""
    return f"/media/alimentos/{slug(ingrediente)}.webp"


def url_remota(ingrediente: str, tamano: str = "Medium") -> str:
    """Foto en TheMealDB (para la vista previa del buscador del administrador)."""
    return f"{API}/images/ingredients/{ingrediente.replace(' ', '%20')}-{tamano}.png"


def descargar(cliente: httpx.Client, ingrediente: str, forzar: bool = False) -> str:
    """Guarda la foto del ingrediente en media/alimentos y devuelve su ruta pública."""
    from PIL import Image  # solo hace falta al descargar, no para arrancar la API

    destino = _archivo(ingrediente)
    if forzar or not destino.exists():
        respuesta = cliente.get(url_remota(ingrediente))
        respuesta.raise_for_status()
        if not respuesta.headers.get("content-type", "").startswith("image/"):
            raise httpx.HTTPError(f"TheMealDB no tiene foto de «{ingrediente}»")
        foto = Image.open(io.BytesIO(respuesta.content)).convert("RGBA")  # conserva el fondo transparente
        foto.thumbnail((300, 300))
        CARPETA.mkdir(parents=True, exist_ok=True)
        foto.save(destino, "WEBP", quality=82, method=6)
    return ruta_imagen(ingrediente)


def _archivo(ingrediente: str) -> Path:
    return CARPETA / f"{slug(ingrediente)}.webp"


def ingredientes(cliente: httpx.Client | None = None) -> list[str]:
    """Nombres de todos los ingredientes de TheMealDB (en inglés), con caché de 1 hora."""
    global _lista
    if _lista and time.time() - _lista[0] < DURACION_CACHE:
        return _lista[1]
    propio = cliente is None
    cliente = cliente or httpx.Client(timeout=15, follow_redirects=True)
    try:
        respuesta = cliente.get(f"{API}/api/json/v1/1/list.php", params={"i": "list"})
        respuesta.raise_for_status()
        nombres = sorted(m["strIngredient"] for m in respuesta.json().get("meals") or [])
    finally:
        if propio:
            cliente.close()
    _lista = (time.time(), nombres)
    return nombres


# Palabras frecuentes en español → inglés, para buscar fotos sin saber inglés
TRADUCCIONES = {
    "arroz": "rice", "pollo": "chicken", "pavo": "turkey", "ternera": "beef", "carne": "beef",
    "cerdo": "pork", "jamon": "ham", "pescado": "fish", "atun": "tuna", "salmon": "salmon",
    "gambas": "prawns", "huevo": "egg", "leche": "milk", "yogur": "yogurt", "queso": "cheese",
    "mantequilla": "butter", "pan": "bread", "pasta": "pasta", "patata": "potato", "alubias": "beans",
    "judias": "beans", "lentejas": "lentils", "garbanzos": "chickpeas", "avena": "oats",
    "tomate": "tomato", "cebolla": "onion", "ajo": "garlic", "zanahoria": "carrot",
    "manzana": "apple", "platano": "banana", "naranja": "orange", "fresa": "strawberr",
    "uva": "grape", "limon": "lemon", "nueces": "walnut", "almendra": "almond", "miel": "honey",
    "chocolate": "chocolate", "aceite": "oil", "setas": "mushroom", "champinones": "mushroom",
}


def buscar(texto: str, limite: int = 24) -> list[dict]:
    """
    Ingredientes cuyo nombre contiene el texto. Se puede buscar en inglés ("rice")
    o en español: con el nombre de un alimento básico ("plátano" → Banana) o con
    una palabra del diccionario TRADUCCIONES ("alubias" → Kidney Beans, Black Beans...).
    """
    t = slug(texto)
    # Traducción rápida con los alimentos básicos: su nombre en español → su imagen
    traducidos = [b["imagen"] for b in cargar_basicos() if b["imagen"] and t in slug(b["nombre"])]
    terminos = {t.replace("-", " ")} | {en for es, en in TRADUCCIONES.items() if t.startswith(es) or es.startswith(t)}
    encontrados = [n for n in ingredientes() if any(term in n.lower() for term in terminos)]
    nombres = list(dict.fromkeys(traducidos + encontrados))[:limite]  # sin repetidos
    return [{"name": n, "preview_url": url_remota(n, "Small")} for n in nombres]


def cargar_basicos_en_catalogo(db: Session) -> int:
    """
    Crea los alimentos básicos que falten y completa la categoría y la imagen de los
    que ya existen (sin tocar sus nutrientes, por si el administrador los corrigió).
    No llama a internet: enlaza solo las imágenes que ya están en media/alimentos.
    Devuelve cuántos alimentos se han creado.
    """
    creados = 0
    for b in cargar_basicos():
        clave = clave_foto(b)
        imagen = ruta_imagen(clave) if _archivo(clave).exists() else None
        alimento = db.query(models.Food).filter(models.Food.name == b["nombre"]).first()
        if alimento is None:
            creados += 1
            db.add(models.Food(
                name=b["nombre"],
                calories=b["kcal"],
                protein=b["proteinas"],
                carbohydrates=b["carbohidratos"],
                fats=b["grasas"],
                fiber=b.get("fibra"),
                sugars=b.get("azucares"),
                category=b["categoria"],
                image_url=imagen,
            ))
        else:
            alimento.category = alimento.category or b["categoria"]
            # Se pone la foto si no tenía, o si tenía otra foto de alimento básico
            # (así al cambiar una foto en alimentos_base.json se actualiza el catálogo)
            if imagen and (not alimento.image_url or alimento.image_url.startswith("/media/alimentos/")):
                alimento.image_url = imagen
    db.commit()
    return creados


def sincronizar(db: Session, forzar: bool = False) -> dict:
    """
    Descarga las fotos de TheMealDB de los alimentos básicos que falten y las asigna
    en el catálogo. Las fotos de Wikimedia Commons ya vienen incluidas: no se descargan.
    Lanza httpx.HTTPError si no hay conexión con TheMealDB.
    """
    resumen = {"creados": cargar_basicos_en_catalogo(db), "descargadas": 0, "asignadas": 0, "sin_foto": []}
    with httpx.Client(timeout=30, follow_redirects=True) as cliente:
        for b in cargar_basicos():
            if not b["imagen"]:
                if not _archivo(b["nombre"]).exists():
                    resumen["sin_foto"].append(b["nombre"])
                continue
            existia = _archivo(b["imagen"]).exists()
            try:
                ruta = descargar(cliente, b["imagen"], forzar=forzar)
            except httpx.HTTPStatusError:
                resumen["sin_foto"].append(b["nombre"])
                continue
            resumen["descargadas"] += (not existia) or forzar
            alimento = db.query(models.Food).filter(models.Food.name == b["nombre"]).first()
            if alimento and alimento.image_url != ruta and not alimento.barcode:
                alimento.image_url = ruta
                resumen["asignadas"] += 1
    db.commit()
    return resumen
