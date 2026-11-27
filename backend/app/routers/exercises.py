
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas
from app.services import ejercicios_api
from app.security import require_admin

router = APIRouter(prefix="/exercises", tags=["Ejercicios"])


# Busca un ejercicio por su ID; si no existe, 404
def _ejercicio(db: Session, ejercicio_id: int) -> models.Exercise:
    ejercicio = db.query(models.Exercise).filter(
        models.Exercise.id == ejercicio_id
    ).first()

    if not ejercicio:
        raise HTTPException(
            status_code=404,
            detail="Ejercicio no encontrado"
        )

    return ejercicio


# Consultar todos los ejercicios
# Permite filtrar por grupo muscular y buscar por nombre
@router.get("/", response_model=list[schemas.ExerciseResponse])
def listar_ejercicios(
    muscle_group: str | None = None,
    search: str | None = Query(None, max_length=50),  # parte del nombre, p. ej. "curl"
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: Session = Depends(get_db)
):
    consulta = db.query(models.Exercise)

    if muscle_group:
        consulta = consulta.filter(
            models.Exercise.muscle_group.ilike(f"%{muscle_group}%")
        )

    if search:
        consulta = consulta.filter(models.Exercise.name.ilike(f"%{search}%"))

    return consulta.order_by(models.Exercise.name).offset(skip).limit(limit).all()


# En cuántas rutinas está cada ejercicio (SOLO ADMINISTRADORES).
# Así el administrador sabe cuáles se usan y cuáles se pueden borrar.
@router.get("/usage")
def uso_de_ejercicios(
    db: Session = Depends(get_db),
    usuario_actual: models.User = Depends(require_admin)
):
    filas = (
        db.query(models.RoutineExercise.exercise_id, func.count(models.RoutineExercise.id))
        .group_by(models.RoutineExercise.exercise_id)
        .all()
    )
    return {str(ejercicio_id): veces for ejercicio_id, veces in filas}


# Consultar un ejercicio por su ID
@router.get("/{ejercicio_id}", response_model=schemas.ExerciseResponse)
def consultar_ejercicio(
    ejercicio_id: int,
    db: Session = Depends(get_db)
):
    return _ejercicio(db, ejercicio_id)


# Actualizar el catálogo desde la API Free Exercise DB (SOLO ADMINISTRADORES).
# Crea los ejercicios que falten, completa sus datos y descarga los GIF que no estén.
# Va antes de "/{ejercicio_id}" en el archivo para que se lea claro, aunque al ser
# POST no se confunde con las rutas GET.
@router.post("/sync")
def sincronizar_ejercicios(
    regenerar_gifs: bool = False,
    db: Session = Depends(get_db),
    usuario_actual: models.User = Depends(require_admin)
):
    try:
        return ejercicios_api.sincronizar(db, regenerar_gifs=regenerar_gifs)
    except httpx.HTTPError:
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail="No se pudo conectar con la API de ejercicios (Free Exercise DB)"
        )


# Crear un ejercicio (SOLO ADMINISTRADORES)
@router.post(
    "/",
    response_model=schemas.ExerciseResponse,
    status_code=201
)
def crear_ejercicio(
    datos: schemas.ExerciseCreate,
    db: Session = Depends(get_db),
    usuario_actual: models.User = Depends(require_admin)
):
    nuevo_ejercicio = models.Exercise(
        name=datos.name,
        description=datos.description,
        muscle_group=datos.muscle_group
    )

    db.add(nuevo_ejercicio)
    db.commit()
    db.refresh(nuevo_ejercicio)

    return nuevo_ejercicio


# Modificar un ejercicio (SOLO ADMINISTRADORES)
@router.put(
    "/{ejercicio_id}",
    response_model=schemas.ExerciseResponse
)
def modificar_ejercicio(
    ejercicio_id: int,
    datos: schemas.ExerciseCreate,
    db: Session = Depends(get_db),
    usuario_actual: models.User = Depends(require_admin)
):
    ejercicio = _ejercicio(db, ejercicio_id)

    ejercicio.name = datos.name
    ejercicio.description = datos.description
    ejercicio.muscle_group = datos.muscle_group

    db.commit()
    db.refresh(ejercicio)

    return ejercicio


# Eliminar un ejercicio (SOLO ADMINISTRADORES)
@router.delete("/{ejercicio_id}", status_code=204)
def eliminar_ejercicio(
    ejercicio_id: int,
    db: Session = Depends(get_db),
    usuario_actual: models.User = Depends(require_admin)
):
    ejercicio = _ejercicio(db, ejercicio_id)

    # Igual que con los alimentos: no se borra un ejercicio que alguien tiene en una rutina
    en_rutina = db.query(models.RoutineExercise).filter(
        models.RoutineExercise.exercise_id == ejercicio_id
    ).first()

    if en_rutina:
        raise HTTPException(
            status_code=409,
            detail="No se puede eliminar el ejercicio porque está en rutinas de usuarios"
        )

    db.delete(ejercicio)
    db.commit()

    return None
