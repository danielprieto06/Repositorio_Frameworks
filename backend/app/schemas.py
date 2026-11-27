
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


# ==============================
# USUARIOS Y AUTENTICACIÓN
# ==============================

# Esquema para iniciar sesión
class UserLogin(BaseModel):
    email: EmailStr
    password: str


# Esquema para devolver el token
class Token(BaseModel):
    access_token: str
    token_type: str


# Esquema para crear un usuario
class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=30)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


# Esquema para mostrar un usuario
class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: EmailStr
    role: str
    birth_date: date | None = None  # se descifra al leerla de la base de datos
    age: int | None = None  # propiedad calculada del modelo User
    created_at: datetime | None = None  # fecha de alta (UTC)


# Lo que hace una cuenta en la app (solo lo ve el administrador). No incluye datos de
# salud: el administrador gestiona cuentas, no tiene por qué ver el peso de nadie.
class UserActivity(BaseModel):
    entrenos: int
    comidas: int
    rutinas: int
    mediciones: int
    ultima_actividad: datetime | None = None


class UserAdminDetail(UserResponse):
    actividad: UserActivity


# Esquema para modificar el perfil propio (PATCH /users/me)
class UserProfileUpdate(BaseModel):
    birth_date: date | None = None

    @field_validator("birth_date")
    @classmethod
    def fecha_valida(cls, valor):
        if valor is not None and not (date(1900, 1, 1) <= valor <= date.today()):
            raise ValueError("La fecha de nacimiento debe estar entre 1900 y hoy")
        return valor


# Esquema para modificar el rol de un usuario
class UserRoleUpdate(BaseModel):
    role: Literal["user", "admin"]


# ==============================
# EJERCICIOS
# ==============================

# Esquema para crear un ejercicio
class ExerciseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(max_length=1000)
    muscle_group: str = Field(min_length=1, max_length=50)


# Esquema para mostrar un ejercicio
class ExerciseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    muscle_group: str
    # Solo los ejercicios importados de Free Exercise DB tienen estos datos
    instructions: str | None = None  # pasos separados por saltos de línea
    equipment: str | None = None
    level: str | None = None
    gif_url: str | None = None  # ruta relativa: la app le pone delante la URL del backend


# ==============================
# ENTRENAMIENTOS
# ==============================

# Esquema para crear un entrenamiento a mano (entreno libre: correr, bici, una clase…)
class WorkoutCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(max_length=1000)  # notas: cómo ha ido, distancia…
    duration_minutes: int | None = Field(default=None, ge=1, le=600)


# Una serie hecha, tal como la envía la app al terminar el modo Entrenar
class WorkoutSetIn(BaseModel):
    exercise_id: int
    reps: int = Field(ge=1, le=200)
    weight: float | None = Field(default=None, ge=0, le=1000, allow_inf_nan=False)  # None = peso corporal


# Lo que llega al terminar una rutina. Vacío = «marcar como hecha» sin detalle (como antes)
class RoutineCompleteIn(BaseModel):
    duration_minutes: int | None = Field(default=None, ge=1, le=600)
    sets: list[WorkoutSetIn] = Field(default_factory=list, max_length=300)


class WorkoutSetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    exercise_id: int | None = None
    exercise_name: str
    set_number: int
    reps: int
    weight: float | None = None


# Esquema para mostrar un entrenamiento
class WorkoutResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    created_at: datetime | None = None
    user_id: int
    duration_minutes: int | None = None
    routine_id: int | None = None
    sets: list[WorkoutSetResponse] = Field(default_factory=list)  # vacío en los entrenos registrados a mano


# ==============================
# ALIMENTOS
# ==============================

# Grupos de alimentos (los mismos filtros que enseña la app)
Categoria = Literal["proteinas", "cereales", "legumbres", "lacteos", "frutas", "verduras", "grasas", "otros"]


# Esquema para crear un alimento
class FoodCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    calories: float = Field(ge=0, allow_inf_nan=False)
    protein: float = Field(ge=0, allow_inf_nan=False)
    carbohydrates: float = Field(ge=0, allow_inf_nan=False)
    fats: float = Field(ge=0, allow_inf_nan=False)
    # Opcionales: el formulario del administrador no los pide
    sugars: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    fiber: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    saturated_fat: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    salt: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    category: Categoria | None = None


# Esquema para mostrar un alimento
class FoodResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    calories: float
    protein: float
    carbohydrates: float
    fats: float
    sugars: float | None = None
    fiber: float | None = None
    saturated_fat: float | None = None
    salt: float | None = None
    brand: str | None = None
    barcode: str | None = None  # solo si viene de Open Food Facts
    image_url: str | None = None  # URL de Open Food Facts o ruta /media/alimentos/... del backend
    category: str | None = None


# Un producto encontrado en Open Food Facts (aún no está en el catálogo).
# Los nutrientes son por cada 100 g, igual que en el catálogo.
class ExternalFood(BaseModel):
    barcode: str
    name: str
    brand: str | None = None
    image_url: str | None = None
    calories: float
    protein: float
    carbohydrates: float
    fats: float
    sugars: float | None = None
    fiber: float | None = None
    saturated_fat: float | None = None
    salt: float | None = None
    nutriscore: str | None = None  # letra de la a a la e
    in_catalog: bool = False  # true si ya se importó antes


# Una foto de ingrediente de TheMealDB que el administrador puede asignar a un alimento
class IngredientImage(BaseModel):
    name: str  # nombre del ingrediente en TheMealDB (en inglés), p. ej. "Brown Rice"
    preview_url: str


class FoodImageSet(BaseModel):
    ingredient: str = Field(min_length=2, max_length=60)


# Petición para copiar un producto de Open Food Facts al catálogo
class FoodImport(BaseModel):
    barcode: str = Field(pattern=r"^\d{6,14}$")


# ==============================
# ALIMENTOS CONSUMIDOS
# ==============================

# Esquema para registrar un alimento consumido
class FoodEntryCreate(BaseModel):
    food_id: int = Field(gt=0)
    quantity_g: float = Field(gt=0, allow_inf_nan=False)


# Esquema para mostrar un alimento consumido
class FoodEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    food_id: int
    quantity_g: float
    calories_total: float
    consumed_at: datetime | None = None


# ==============================
# PROGRESO FÍSICO
# ==============================

# Esquema para registrar el progreso físico
class ProgressCreate(BaseModel):
    weight: float = Field(gt=0, allow_inf_nan=False)
    height: float = Field(gt=0, allow_inf_nan=False)


# Esquema para mostrar el progreso físico
class ProgressResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    weight: float
    height: float
    created_at: datetime
    user_id: int


# ==============================
# RUTINAS
# ==============================

# Un ejercicio dentro de una rutina, tal como lo envía la app
class RoutineExerciseIn(BaseModel):
    exercise_id: int
    sets: int = Field(ge=1, le=20)
    reps: int = Field(ge=1, le=100)
    weight: float | None = Field(default=None, ge=0, le=1000, allow_inf_nan=False)  # kg; None = peso corporal
    rest_seconds: int | None = Field(default=None, ge=0, le=900)


# Esquema para crear o modificar una rutina
class RoutineCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    weekdays: list[int] = Field(default_factory=list, max_length=7)  # 1 = lunes … 7 = domingo
    goal: Literal["fuerza", "hipertrofia", "resistencia"] | None = None
    exercises: list[RoutineExerciseIn] = Field(min_length=1, max_length=30)

    # Días válidos y sin repetir; se guardan ordenados
    @field_validator("weekdays")
    @classmethod
    def dias_validos(cls, dias: list[int]) -> list[int]:
        if any(d < 1 or d > 7 for d in dias):
            raise ValueError("Los días van del 1 (lunes) al 7 (domingo)")
        if len(set(dias)) != len(dias):
            raise ValueError("Hay días repetidos")
        return sorted(dias)


# Un ejercicio de la rutina en la respuesta: incluye su nombre y grupo para pintarlo
class RoutineExerciseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    exercise_id: int
    exercise_name: str
    muscle_group: str
    gif_url: str | None = None  # GIF del ejercicio (la miniatura es la misma ruta acabada en .jpg)
    position: int
    sets: int
    reps: int
    weight: float | None = None
    rest_seconds: int | None = None


# Esquema para mostrar una rutina
class RoutineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    weekdays: list[int]
    goal: str | None = None
    created_at: datetime | None = None
    exercises: list[RoutineExerciseResponse]

    # En la base de datos los días son el texto "1,4"; la API los devuelve como lista
    @field_validator("weekdays", mode="before")
    @classmethod
    def dias_desde_texto(cls, valor):
        if isinstance(valor, str):
            return [int(d) for d in valor.split(",") if d]
        return valor
