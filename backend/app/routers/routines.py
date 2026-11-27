from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas
from app.security import get_current_user

router = APIRouter(
    prefix="/routines",
    tags=["Rutinas"]
)


# Busca una rutina del usuario; si no existe o es de otro, 404 (no se revela que existe)
def _rutina_del_usuario(db: Session, rutina_id: int, usuario_id: int) -> models.Routine:
    rutina = db.query(models.Routine).filter(
        models.Routine.id == rutina_id,
        models.Routine.user_id == usuario_id
    ).first()

    if not rutina:
        raise HTTPException(
            status_code=404,
            detail="Rutina no encontrada"
        )

    return rutina


# Convierte los ejercicios recibidos en filas de la tabla, comprobando que existen
def _ejercicios(db: Session, datos: list[schemas.RoutineExerciseIn]) -> list[models.RoutineExercise]:
    ids = {e.exercise_id for e in datos}
    existentes = {
        e.id for e in db.query(models.Exercise.id).filter(models.Exercise.id.in_(ids)).all()
    }
    faltan = ids - existentes
    if faltan:
        raise HTTPException(
            status_code=404,
            detail=f"No existe el ejercicio con ID {min(faltan)}"
        )

    return [
        models.RoutineExercise(
            exercise_id=e.exercise_id,
            position=posicion,
            sets=e.sets,
            reps=e.reps,
            weight=e.weight,
            rest_seconds=e.rest_seconds,
        )
        for posicion, e in enumerate(datos)
    ]


# Los días se guardan como texto "1,4" (ver models.Routine.weekdays)
def _dias_a_texto(dias: list[int]) -> str:
    return ",".join(str(d) for d in dias)


# Texto de un ejercicio para el historial: "Sentadilla 4x8 · 60 kg"
def _resumen(item: models.RoutineExercise) -> str:
    texto = f"{item.exercise_name} {item.sets}x{item.reps}"
    if item.weight:
        texto += f" · {item.weight:g} kg"
    return texto


# Consultar las rutinas del usuario autenticado
@router.get("/", response_model=list[schemas.RoutineResponse])
def listar_rutinas(
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    return (
        db.query(models.Routine)
        .filter(models.Routine.user_id == int(usuario_actual))
        .order_by(models.Routine.id)
        .all()
    )


# Consultar una rutina por su ID
@router.get("/{rutina_id}", response_model=schemas.RoutineResponse)
def consultar_rutina(
    rutina_id: int,
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    return _rutina_del_usuario(db, rutina_id, int(usuario_actual))


# Crear una rutina con sus ejercicios
@router.post("/", response_model=schemas.RoutineResponse, status_code=201)
def crear_rutina(
    datos: schemas.RoutineCreate,
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    rutina = models.Routine(
        name=datos.name,
        weekdays=_dias_a_texto(datos.weekdays),
        goal=datos.goal,
        user_id=int(usuario_actual),
        exercises=_ejercicios(db, datos.exercises),
    )

    db.add(rutina)
    db.commit()
    db.refresh(rutina)

    return rutina


# Modificar una rutina: se sustituyen el nombre, los días, el objetivo y la lista de ejercicios
@router.put("/{rutina_id}", response_model=schemas.RoutineResponse)
def modificar_rutina(
    rutina_id: int,
    datos: schemas.RoutineCreate,
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    rutina = _rutina_del_usuario(db, rutina_id, int(usuario_actual))

    rutina.name = datos.name
    rutina.weekdays = _dias_a_texto(datos.weekdays)
    rutina.goal = datos.goal
    # delete-orphan: los ejercicios que ya no están en la lista se borran solos
    rutina.exercises = _ejercicios(db, datos.exercises)

    db.commit()
    db.refresh(rutina)

    return rutina


# Eliminar una rutina (sus ejercicios se borran con ella)
@router.delete("/{rutina_id}", status_code=204)
def eliminar_rutina(
    rutina_id: int,
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    rutina = _rutina_del_usuario(db, rutina_id, int(usuario_actual))

    db.delete(rutina)
    db.commit()

    return None


# "60×8" o "pc×12" (peso corporal), para el resumen del historial
def _serie(reps: int, peso: float | None) -> str:
    return f"{peso:g}×{reps}" if peso else f"pc×{reps}"


# Terminar la rutina y guardarla en el historial.
#  - Sin datos (o {}): «marcar como hecha»; el resumen sale de la rutina tal como está planeada.
#  - Con las series del modo Entrenar: se guardan las series hechas de verdad (con el peso de
#    cada una, que puede variar), la duración, y el resumen sale de lo que se hizo.
# En los dos casos es un entreno más: el historial, la racha y Progreso funcionan igual.
@router.post(
    "/{rutina_id}/complete",
    response_model=schemas.WorkoutResponse,
    status_code=201
)
def completar_rutina(
    rutina_id: int,
    datos: schemas.RoutineCompleteIn | None = Body(default=None),
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    rutina = _rutina_del_usuario(db, rutina_id, int(usuario_actual))
    datos = datos or schemas.RoutineCompleteIn()

    series = []
    if datos.sets:
        ids = {s.exercise_id for s in datos.sets}
        nombres = dict(
            db.query(models.Exercise.id, models.Exercise.name).filter(models.Exercise.id.in_(ids)).all()
        )
        faltan = ids - nombres.keys()
        if faltan:
            raise HTTPException(status_code=404, detail=f"No existe el ejercicio con ID {min(faltan)}")
        # El número de serie se cuenta dentro de cada ejercicio (1, 2, 3…), en el orden recibido
        cuenta: dict[int, int] = {}
        for s in datos.sets:
            cuenta[s.exercise_id] = cuenta.get(s.exercise_id, 0) + 1
            series.append(models.WorkoutSet(
                exercise_id=s.exercise_id,
                exercise_name=nombres[s.exercise_id],
                set_number=cuenta[s.exercise_id],
                reps=s.reps,
                weight=s.weight,
            ))
        # Resumen: "Sentadilla 60×8, 60×8, 65×6 · Prensa de piernas 120×10, …"
        por_ejercicio: dict[str, list[str]] = {}
        for s in series:
            por_ejercicio.setdefault(s.exercise_name, []).append(_serie(s.reps, s.weight))
        descripcion = " · ".join(f"{n} {', '.join(v)}" for n, v in por_ejercicio.items())
    else:
        descripcion = ", ".join(_resumen(item) for item in rutina.exercises)

    entrenamiento = models.Workout(
        title=rutina.name,
        # El historial admite 1000 caracteres de descripción: se recorta si es muy largo
        description=descripcion[:1000],
        duration_minutes=datos.duration_minutes,
        routine_id=rutina.id,
        user_id=int(usuario_actual),
        sets=series,
    )

    db.add(entrenamiento)
    db.commit()
    db.refresh(entrenamiento)

    return entrenamiento


# La última vez que se hizo la rutina con el modo Entrenar: sus series, para que la app
# proponga los mismos pesos y repeticiones (y se vea si se progresa). 404 si nunca se hizo.
@router.get("/{rutina_id}/last-session", response_model=schemas.WorkoutResponse)
def ultima_sesion(
    rutina_id: int,
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    rutina = _rutina_del_usuario(db, rutina_id, int(usuario_actual))
    ultima = (
        db.query(models.Workout)
        .filter(
            models.Workout.routine_id == rutina.id,
            models.Workout.sets.any(),
        )
        .order_by(models.Workout.id.desc())
        .first()
    )
    if ultima is None:
        raise HTTPException(status_code=404, detail="Todavía no has entrenado esta rutina")
    return ultima
