import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.security import require_admin
from app.services import imagenes_api

# Fotos de los alimentos con la API de TheMealDB (explicada en app/services/imagenes_api.py).
# Todo es SOLO PARA ADMINISTRADORES: cambia el catálogo que ven todos los usuarios.
router = APIRouter(
    prefix="/foods/images",
    tags=["Nutrición - Fotos de alimentos (TheMealDB)"]
)


def _error_api() -> HTTPException:
    return HTTPException(status_code=503, detail="No se pudo conectar con TheMealDB")


# Buscar fotos de ingredientes por nombre ("arroz", "rice", "chicken"...)
@router.get("/search", response_model=list[schemas.IngredientImage])
def buscar_fotos(
    q: str = Query(min_length=2, max_length=40),
    administrador: models.User = Depends(require_admin)
):
    try:
        return imagenes_api.buscar(q.strip())
    except httpx.HTTPError:
        raise _error_api()


# Descargar las fotos de los alimentos básicos que falten (y crear los básicos que falten)
@router.post("/sync")
def sincronizar_fotos(
    regenerar: bool = False,
    db: Session = Depends(get_db),
    administrador: models.User = Depends(require_admin)
):
    try:
        return imagenes_api.sincronizar(db, forzar=regenerar)
    except httpx.HTTPError:
        db.rollback()
        raise _error_api()


# Poner a un alimento la foto de un ingrediente de TheMealDB
@router.put("/{alimento_id}", response_model=schemas.FoodResponse)
def asignar_foto(
    alimento_id: int,
    datos: schemas.FoodImageSet,
    db: Session = Depends(get_db),
    administrador: models.User = Depends(require_admin)
):
    alimento = db.get(models.Food, alimento_id)
    if alimento is None:
        raise HTTPException(status_code=404, detail="Alimento no encontrado")
    try:
        with httpx.Client(timeout=20, follow_redirects=True) as cliente:
            alimento.image_url = imagenes_api.descargar(cliente, datos.ingredient.strip())
    except httpx.HTTPStatusError:
        raise HTTPException(status_code=404, detail="TheMealDB no tiene foto de ese ingrediente")
    except httpx.HTTPError:
        raise _error_api()
    db.commit()
    db.refresh(alimento)
    return alimento
