from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas
from app.security import get_current_user
from app.services import alimentos_api

# Alimentos de la API Open Food Facts (explicada en app/services/alimentos_api.py).
# Cualquier usuario con sesión puede buscar e importar: los datos vienen de la API,
# no los escribe el usuario, así que el catálogo no se llena de datos inventados.
router = APIRouter(
    prefix="/foods/external",
    tags=["Nutrición - Open Food Facts"]
)


def _error_api(error: alimentos_api.ApiNoDisponible) -> HTTPException:
    # 503 = servicio externo no disponible; el mensaje se enseña tal cual en la app
    return HTTPException(status_code=503, detail=str(error))


def _codigos_en_catalogo(db: Session, codigos: list[str]) -> set[str]:
    filas = db.query(models.Food.barcode).filter(models.Food.barcode.in_(codigos)).all()
    return {codigo for (codigo,) in filas}


# Buscar productos por nombre (p. ej. "yogur griego" o "pan integral")
@router.get("/search", response_model=list[schemas.ExternalFood])
def buscar_alimentos(
    q: str = Query(min_length=2, max_length=80),
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    try:
        resultados = alimentos_api.buscar(q.strip())
    except alimentos_api.ApiNoDisponible as error:
        raise _error_api(error)

    en_catalogo = _codigos_en_catalogo(db, [r["barcode"] for r in resultados])
    return [{**r, "in_catalog": r["barcode"] in en_catalogo} for r in resultados]


# Consultar un producto por su código de barras
@router.get("/{codigo}", response_model=schemas.ExternalFood)
def consultar_por_codigo(
    codigo: str = Path(pattern=r"^\d{6,14}$"),
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    try:
        producto = alimentos_api.por_codigo(codigo)
    except alimentos_api.ApiNoDisponible as error:
        raise _error_api(error)

    if producto is None:
        raise HTTPException(
            status_code=404,
            detail="Producto no encontrado o sin información nutricional"
        )

    producto["in_catalog"] = bool(_codigos_en_catalogo(db, [codigo]))
    return producto


# Copiar un producto de Open Food Facts al catálogo de FitLife.
# Devuelve el alimento del catálogo (201 si se acaba de crear, 200 si ya estaba),
# que ya se puede usar para registrar comidas como cualquier otro.
@router.post("/import", response_model=schemas.FoodResponse, status_code=201)
def importar_alimento(
    datos: schemas.FoodImport,
    response: Response,
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    existente = db.query(models.Food).filter(models.Food.barcode == datos.barcode).first()
    if existente:
        response.status_code = 200
        return existente

    try:
        producto = alimentos_api.por_codigo(datos.barcode)
    except alimentos_api.ApiNoDisponible as error:
        raise _error_api(error)

    if producto is None:
        raise HTTPException(
            status_code=404,
            detail="Producto no encontrado o sin información nutricional"
        )

    # El nombre es único en el catálogo: si ya hay uno igual, se añade la marca o el código
    nombre = producto["name"]
    if db.query(models.Food).filter(models.Food.name == nombre).first():
        nombre = f"{nombre} ({producto['brand'] or producto['barcode']})"[:80]

    campos = {k: v for k, v in producto.items() if k != "nutriscore"}
    campos["name"] = nombre
    alimento = models.Food(**campos)
    db.add(alimento)
    db.commit()
    db.refresh(alimento)
    return alimento
