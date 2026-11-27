"""
Búsqueda de alimentos en la API de Open Food Facts.

Open Food Facts (https://world.openfoodfacts.org) es una base de datos libre y
colaborativa con más de 3 millones de productos de todo el mundo (muchos de
supermercados españoles). Es gratuita y no necesita clave.

  - Licencia de los datos: Open Database License (ODbL). Se pueden usar gratis,
    también en apps comerciales, citando la fuente («Datos de Open Food Facts»).
  - Licencia de las fotos: Creative Commons BY-SA.

Rutas que se usan (siempre con un User-Agent propio, como pide la API):
  - Búsqueda por texto: GET https://world.openfoodfacts.org/cgi/search.pl
        ?search_terms=yogur&json=1&page_size=20&fields=...
  - Producto por código de barras: GET https://world.openfoodfacts.org/api/v2/product/<código>
        ?fields=...

Límites de uso: 10 búsquedas y 15 consultas de producto por minuto. Por eso la app
solo busca al pulsar «Buscar» (no mientras se escribe) y aquí se guardan las
respuestas 10 minutos en memoria: repetir la misma búsqueda no gasta peticiones.

Todos los nutrientes se devuelven por cada 100 g, igual que el catálogo de FitLife:
así las calorías de una comida se calculan igual (kcal × gramos / 100).
"""

import re
import time
import unicodedata

import httpx

API = "https://world.openfoodfacts.org"
# Solo caracteres ASCII: las cabeceras HTTP no admiten tildes ni «º»
USER_AGENT = "FitLife/1.0 (proyecto educativo 2 DAM - IES Ribera del Tajo)"
CAMPOS = ",".join([
    "code", "product_name", "product_name_es", "generic_name_es", "brands",
    "image_front_small_url", "image_front_url", "nutriments", "nutriscore_grade",
])
DURACION_CACHE = 600  # segundos

_cache: dict[str, tuple[float, object]] = {}


class ApiNoDisponible(Exception):
    """La API no responde, da error o ha limitado las peticiones."""


def _consultar(url: str, params: dict) -> dict:
    """GET a la API con caché en memoria. Lanza ApiNoDisponible si falla."""
    clave = url + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    guardado = _cache.get(clave)
    if guardado and time.time() - guardado[0] < DURACION_CACHE:
        return guardado[1]

    try:
        respuesta = httpx.get(
            url,
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=15,
            follow_redirects=True,
        )
    except httpx.HTTPError as error:
        raise ApiNoDisponible("No se pudo conectar con Open Food Facts") from error

    # 404 en un código de barras = producto que no existe: no es un fallo de la API
    if respuesta.status_code == 404:
        datos = {"status": 0}
    elif respuesta.status_code == 429:
        raise ApiNoDisponible("Demasiadas búsquedas seguidas: espera un minuto")
    elif respuesta.status_code >= 400:
        raise ApiNoDisponible(f"Open Food Facts respondió con error {respuesta.status_code}")
    else:
        try:
            datos = respuesta.json()
        except ValueError as error:
            raise ApiNoDisponible("Open Food Facts devolvió una respuesta no válida") from error

    _cache[clave] = (time.time(), datos)
    return datos


def _numero(nutrientes: dict, clave: str) -> float | None:
    """Valor de un nutriente por 100 g, redondeado; None si el producto no lo trae."""
    valor = nutrientes.get(f"{clave}_100g")
    try:
        return round(float(valor), 2) if valor is not None else None
    except (TypeError, ValueError):
        return None


def _limpiar_marca(marca: str) -> str | None:
    """'DIA RETAIL ESPAÑA S.A.U.' → 'Dia Retail España' (sin forma jurídica ni mayúsculas)."""
    marca = re.sub(r"[\s,]+(S\.?\s?A\.?\s?U\.?|S\.?\s?A\.?|S\.?\s?L\.?|S\.?\s?COOP\.?(\s?V\.?)?)$", "",
                   marca.strip(), flags=re.IGNORECASE).strip(" .,")
    if marca.isupper() and len(marca) > 3:
        marca = marca.title()
    return marca or None


def normalizar(producto: dict) -> dict | None:
    """
    Convierte un producto de Open Food Facts al formato de FitLife.
    Devuelve None si le falta el nombre o la información nutricional básica.
    """
    nutrientes = producto.get("nutriments") or {}

    kcal = _numero(nutrientes, "energy-kcal")
    if kcal is None:
        # Algunos productos solo traen la energía en kilojulios: 1 kcal = 4,184 kJ
        kj = _numero(nutrientes, "energy")
        kcal = round(kj / 4.184, 2) if kj is not None else None

    nombre = (
        producto.get("product_name_es")
        or producto.get("product_name")
        or producto.get("generic_name_es")
        or ""
    ).strip()
    codigo = str(producto.get("code") or "").strip()

    macros = [_numero(nutrientes, c) for c in ("proteins", "carbohydrates", "fat")]
    if not nombre or not codigo.isdigit() or kcal is None or None in macros:
        return None

    marca = _limpiar_marca((producto.get("brands") or "").split(",")[0])
    nutriscore = producto.get("nutriscore_grade")
    return {
        "barcode": codigo,
        "name": nombre[:80],
        "brand": marca,
        # La foto de 400 px se ve nítida también en la ficha; la de 200 px, borrosa
        "image_url": producto.get("image_front_url") or producto.get("image_front_small_url"),
        "calories": kcal,
        "protein": macros[0],
        "carbohydrates": macros[1],
        "fats": macros[2],
        "sugars": _numero(nutrientes, "sugars"),
        "fiber": _numero(nutrientes, "fiber"),
        "saturated_fat": _numero(nutrientes, "saturated-fat"),
        "salt": _numero(nutrientes, "salt"),
        "nutriscore": nutriscore if nutriscore in ("a", "b", "c", "d", "e") else None,
    }


def _palabras(texto: str) -> list[str]:
    """'Arroz Blanco, 1 kg' → ['arroz', 'blanco', '1', 'kg'] (minúsculas y sin tildes)."""
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", sin_tildes.lower())


def _puntuacion(producto: dict, buscadas: list[str]) -> tuple:
    """
    Cuánto se parece un producto a lo que se busca (más alto = mejor):
      1. cuántas palabras buscadas aparecen en el nombre;
      2. si el nombre EMPIEZA por lo buscado («Arroz blanco» antes que «Leche con arroz»);
      3. que traiga foto y Nutri-Score (ficha más completa);
      4. nombres cortos primero: suelen ser el producto genérico, no una variante rara.
    """
    nombre = _palabras(producto["name"])
    coinciden = sum(1 for p in buscadas if any(n.startswith(p) for n in nombre))
    empieza = nombre[: len(buscadas)] == buscadas
    completo = (producto["image_url"] is not None) + (producto["nutriscore"] is not None)
    return (coinciden, empieza, completo, -len(nombre))


def buscar(texto: str, limite: int = 12) -> list[dict]:
    """
    Productos que coinciden con el texto, de más a menos parecidos.

    La búsqueda de Open Food Facts es muy amplia: «arroz blanco» devuelve también
    leches de arroz, tortitas, platos preparados y el mismo arroz de 40 marcas. Por eso
    se piden 50 resultados y aquí se filtran:
      - se quedan los que tienen en el NOMBRE todas las palabras buscadas
        (si no queda ninguno, los que tengan alguna);
      - se quitan los repetidos (mismo nombre y marca, o mismo código de barras);
      - se ordenan por parecido y se devuelven los mejores (12 por defecto).
    """
    datos = _consultar(f"{API}/cgi/search.pl", {
        "search_terms": texto,
        "search_simple": 1,
        "action": "process",
        "json": 1,
        "page_size": 50,
        "lc": "es",  # nombres en español cuando existan
        "cc": "es",  # productos de España
        "fields": CAMPOS,
    })
    productos = [r for r in (normalizar(p) for p in datos.get("products") or []) if r]
    buscadas = [p for p in _palabras(texto) if len(p) > 1] or _palabras(texto)

    def contiene(producto: dict, todas: bool) -> bool:
        nombre = _palabras(producto["name"])
        hay = [any(n.startswith(p) for n in nombre) for p in buscadas]
        return all(hay) if todas else any(hay)

    candidatos = [p for p in productos if contiene(p, True)] or [p for p in productos if contiene(p, False)]
    candidatos.sort(key=lambda p: _puntuacion(p, buscadas), reverse=True)

    # Sin repetidos: el mismo código de barras, o el mismo nombre de la misma marca
    vistos, unicos = set(), []
    for r in candidatos:
        claves = {r["barcode"], " ".join(_palabras(r["name"])) + "|" + (r["brand"] or "").lower()}
        if vistos & claves:
            continue
        vistos |= claves
        unicos.append(r)
    return unicos[:limite]


def por_codigo(codigo: str) -> dict | None:
    """Un producto por su código de barras, o None si no existe o no tiene datos."""
    datos = _consultar(f"{API}/api/v2/product/{codigo}", {"fields": CAMPOS})
    if datos.get("status") != 1 or not datos.get("product"):
        return None
    producto = dict(datos["product"])
    producto.setdefault("code", codigo)
    return normalizar(producto)
