
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app import models, schemas
from app.security import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user,
    require_admin
)


router = APIRouter(
    prefix="/users",
    tags=["Usuarios"]
)


# ==============================
# CONSULTAR PERFIL
# ==============================

@router.get("/me", response_model=schemas.UserResponse)
def consultar_perfil(
    usuario_actual: str = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    usuario = db.get(models.User, int(usuario_actual))

    if not usuario:
        raise HTTPException(
            status_code=404,
            detail="Usuario no encontrado"
        )

    return usuario


# Modificar el perfil propio (por ahora, la fecha de nacimiento)
@router.patch("/me", response_model=schemas.UserResponse)
def modificar_perfil(
    datos: schemas.UserProfileUpdate,
    usuario_actual: str = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    usuario = db.get(models.User, int(usuario_actual))

    if not usuario:
        raise HTTPException(
            status_code=404,
            detail="Usuario no encontrado"
        )

    # Se cifra al guardar gracias a EncryptedDate (app/crypto.py)
    usuario.birth_date = datos.birth_date

    db.commit()
    db.refresh(usuario)

    return usuario


# ==============================
# REGISTRAR USUARIO
# ==============================

@router.post(
    "/",
    response_model=schemas.UserResponse,
    status_code=201
)
def registrar_usuario(
    usuario: schemas.UserCreate,
    db: Session = Depends(get_db)
):
    usuario_existente = db.query(models.User).filter(
        models.User.username == usuario.username
    ).first()

    if usuario_existente:
        raise HTTPException(
            status_code=409,
            detail="El nombre de usuario ya está registrado"
        )

    email_existente = db.query(models.User).filter(
        models.User.email == usuario.email
    ).first()

    if email_existente:
        raise HTTPException(
            status_code=409,
            detail="El correo electrónico ya está registrado"
        )

    nuevo_usuario = models.User(
        username=usuario.username,
        email=usuario.email,
        hashed_password=hash_password(usuario.password),
        role="user"
    )

    try:
        db.add(nuevo_usuario)
        db.commit()
        db.refresh(nuevo_usuario)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="El nombre de usuario o el correo ya están registrados"
        )

    return nuevo_usuario


# ==============================
# INICIAR SESIÓN
# ==============================

@router.post("/login", response_model=schemas.Token)
def iniciar_sesion(
    datos: schemas.UserLogin,
    db: Session = Depends(get_db)
):
    usuario = db.query(models.User).filter(
        models.User.email == datos.email
    ).first()

    if not usuario:
        raise HTTPException(
            status_code=401,
            detail="Correo o contraseña incorrectos"
        )

    if not verify_password(
        datos.password,
        usuario.hashed_password
    ):
        raise HTTPException(
            status_code=401,
            detail="Correo o contraseña incorrectos"
        )

    token = create_access_token({
        "sub": str(usuario.id)
    })

    return {
        "access_token": token,
        "token_type": "bearer"
    }


# ==============================
# ADMINISTRACIÓN DE USUARIOS
# ==============================

# Listar todos los usuarios
@router.get(
    "/admin/users",
    response_model=list[schemas.UserResponse]
)
def listar_usuarios(
    administrador: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    return db.query(models.User).order_by(
        models.User.id
    ).all()


# Cambiar el rol de un usuario
@router.patch(
    "/admin/users/{user_id}/role",
    response_model=schemas.UserResponse
)
def cambiar_rol_usuario(
    user_id: int,
    datos: schemas.UserRoleUpdate,
    administrador: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    usuario = db.get(models.User, user_id)

    if usuario is None:
        raise HTTPException(
            status_code=404,
            detail="Usuario no encontrado"
        )

    # No permitir retirar el último administrador
    if usuario.role == "admin" and datos.role == "user":

        total_administradores = db.query(models.User).filter(
            models.User.role == "admin"
        ).count()

        if total_administradores <= 1:
            raise HTTPException(
                status_code=409,
                detail="No se puede quitar el rol al último administrador"
            )

    usuario.role = datos.role

    db.commit()
    db.refresh(usuario)

    return usuario


# Ficha de una cuenta con su actividad (cuántos registros tiene y cuándo usó la app por última vez)
@router.get(
    "/admin/users/{user_id}",
    response_model=schemas.UserAdminDetail
)
def consultar_usuario(
    user_id: int,
    administrador: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    usuario = db.get(models.User, user_id)

    if usuario is None:
        raise HTTPException(
            status_code=404,
            detail="Usuario no encontrado"
        )

    def contar(modelo):
        return db.query(modelo).filter(modelo.user_id == user_id).count()

    # Última actividad: el registro más reciente de comidas, entrenos o mediciones
    fechas = [
        db.query(func.max(models.FoodEntry.consumed_at)).filter(models.FoodEntry.user_id == user_id).scalar(),
        db.query(func.max(models.Workout.created_at)).filter(models.Workout.user_id == user_id).scalar(),
        db.query(func.max(models.Progress.created_at)).filter(models.Progress.user_id == user_id).scalar(),
    ]

    respuesta = schemas.UserAdminDetail.model_validate({
        # Sin fecha de nacimiento ni edad: son datos de salud cifrados y el admin no los necesita
        **schemas.UserResponse.model_validate(usuario).model_dump(exclude={"birth_date", "age"}),
        "actividad": {
            "entrenos": contar(models.Workout),
            "comidas": contar(models.FoodEntry),
            "rutinas": contar(models.Routine),
            "mediciones": contar(models.Progress),
            "ultima_actividad": max((f for f in fechas if f), default=None),
        },
    })
    return respuesta


# Borrar una cuenta y TODOS sus datos (entrenos, comidas, mediciones y rutinas).
# Un administrador no puede borrarse a sí mismo (se quedaría fuera) ni borrar al último admin.
@router.delete(
    "/admin/users/{user_id}",
    status_code=204
)
def eliminar_usuario(
    user_id: int,
    administrador: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    usuario = db.get(models.User, user_id)

    if usuario is None:
        raise HTTPException(
            status_code=404,
            detail="Usuario no encontrado"
        )

    if usuario.id == administrador.id:
        raise HTTPException(
            status_code=409,
            detail="No puedes borrar tu propia cuenta desde el panel"
        )

    if usuario.role == "admin":
        total_administradores = db.query(models.User).filter(
            models.User.role == "admin"
        ).count()
        if total_administradores <= 1:
            raise HTTPException(
                status_code=409,
                detail="No se puede borrar al último administrador"
            )

    # Primero los datos que dependen del usuario (claves ajenas) y después la cuenta.
    # Las rutinas borran sus ejercicios solas (cascade en models.Routine)
    for rutina in db.query(models.Routine).filter(models.Routine.user_id == user_id).all():
        db.delete(rutina)
    for modelo in (models.FoodEntry, models.Workout, models.Progress):
        db.query(modelo).filter(modelo.user_id == user_id).delete()
    db.delete(usuario)
    db.commit()

    return None
