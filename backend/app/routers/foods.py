
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app import models, schemas
from app.security import require_admin

router = APIRouter(
    prefix="/foods",
    tags=["Nutrición - Alimentos"]
)


# Busca un alimento por su ID; si no existe, 404
def _alimento(db: Session, alimento_id: int) -> models.Food:
    alimento = db.query(models.Food).filter(
        models.Food.id == alimento_id
    ).first()

    if not alimento:
        raise HTTPException(
            status_code=404,
            detail="Alimento no encontrado"
        )

    return alimento


# Consultar todos los alimentos. Se puede filtrar por grupo (category) y buscar por nombre.
# El catálogo básico ya tiene más de 80 alimentos: el límite por defecto es 500.
@router.get("/", response_model=list[schemas.FoodResponse])
def listar_alimentos(
    category: schemas.Categoria | None = None,
    search: str | None = Query(None, max_length=50),
    skip: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=1000),
    db: Session = Depends(get_db)
):
    consulta = db.query(models.Food)
    if category:
        consulta = consulta.filter(models.Food.category == category)
    if search:
        consulta = consulta.filter(models.Food.name.ilike(f"%{search}%"))
    return consulta.order_by(models.Food.name).offset(skip).limit(limit).all()


# Cuántas veces se ha registrado cada alimento (SOLO ADMINISTRADORES).
# Sirve para saber qué se usa y qué se puede borrar sin afectar a nadie.
@router.get("/usage")
def uso_de_alimentos(
    db: Session = Depends(get_db),
    usuario_actual: models.User = Depends(require_admin)
):
    filas = (
        db.query(models.FoodEntry.food_id, func.count(models.FoodEntry.id))
        .group_by(models.FoodEntry.food_id)
        .all()
    )
    return {str(food_id): veces for food_id, veces in filas}


# Consultar un alimento por su ID
@router.get("/{alimento_id}", response_model=schemas.FoodResponse)
def consultar_alimento(
    alimento_id: int,
    db: Session = Depends(get_db)
):
    return _alimento(db, alimento_id)


# Añadir un alimento
@router.post(
    "/",
    response_model=schemas.FoodResponse,
    status_code=201
)
def crear_alimento(
    datos: schemas.FoodCreate,
    db: Session = Depends(get_db),
    usuario_actual: models.User = Depends(require_admin)
):
    alimento_existente = db.query(models.Food).filter(
        models.Food.name == datos.name
    ).first()

    if alimento_existente:
        raise HTTPException(
            status_code=409,
            detail="Ya existe un alimento con ese nombre"
        )

    nuevo_alimento = models.Food(**datos.model_dump())

    try:
        db.add(nuevo_alimento)
        db.commit()
        db.refresh(nuevo_alimento)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="No se pudo crear el alimento por un conflicto con los datos"
        )

    return nuevo_alimento


# Modificar un alimento
@router.put(
    "/{alimento_id}",
    response_model=schemas.FoodResponse
)
def modificar_alimento(
    alimento_id: int,
    datos: schemas.FoodCreate,
    db: Session = Depends(get_db),
    usuario_actual: models.User = Depends(require_admin)
):
    alimento = _alimento(db, alimento_id)

    alimento_existente = db.query(models.Food).filter(
        models.Food.name == datos.name,
        models.Food.id != alimento_id
    ).first()

    if alimento_existente:
        raise HTTPException(
            status_code=409,
            detail="Ya existe otro alimento con ese nombre"
        )

    # exclude_unset: los nutrientes extra que no se envían (el formulario de la app
    # no los pide) se conservan, así no se pierden los datos de Open Food Facts
    for campo, valor in datos.model_dump(exclude_unset=True).items():
        setattr(alimento, campo, valor)

    try:
        db.commit()
        db.refresh(alimento)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="No se pudo modificar el alimento por un conflicto con los datos"
        )

    return alimento


# Eliminar un alimento
@router.delete(
    "/{alimento_id}",
    status_code=204
)
def eliminar_alimento(
    alimento_id: int,
    db: Session = Depends(get_db),
    usuario_actual: models.User = Depends(require_admin)
):
    alimento = _alimento(db, alimento_id)

    # Comprobar si el alimento está registrado en alguna comida
    alimento_en_uso = db.query(models.FoodEntry).filter(
        models.FoodEntry.food_id == alimento_id
    ).first()

    if alimento_en_uso:
        raise HTTPException(
            status_code=409,
            detail="No se puede eliminar el alimento porque está siendo utilizado en registros de comidas"
        )

    try:
        db.delete(alimento)
        db.commit()

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="No se puede eliminar el alimento porque está relacionado con otros registros"
        )

    return None
