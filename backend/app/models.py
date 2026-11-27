
from sqlalchemy import Column, Integer, String, Text, ForeignKey, DateTime, Float
from sqlalchemy.orm import relationship
from datetime import date, datetime
from app.database import Base
from app.crypto import EncryptedDate, EncryptedFloat


# Modelo de usuarios
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    role = Column(String, nullable=False, default="user", server_default="user")
    birth_date = Column(EncryptedDate, nullable=True)  # dato sensible: se guarda cifrado
    created_at = Column(DateTime, default=datetime.utcnow)  # fecha de alta (UTC)

    # Edad calculada a partir de la fecha de nacimiento (no se guarda)
    @property
    def age(self):
        if self.birth_date is None:
            return None
        hoy = date.today()
        cumplido = (hoy.month, hoy.day) >= (self.birth_date.month, self.birth_date.day)
        return hoy.year - self.birth_date.year - (0 if cumplido else 1)


# Modelo de ejercicios
class Exercise(Base):
    __tablename__ = "exercises"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    description = Column(Text)
    muscle_group = Column(String)
    # Datos que vienen de la API Free Exercise DB (ver app/services/ejercicios_api.py)
    instructions = Column(Text, nullable=True)  # pasos en español, uno por línea
    equipment = Column(String, nullable=True)  # "barra", "mancuernas", "polea"...
    level = Column(String, nullable=True)  # "principiante", "intermedio" o "avanzado"
    gif_url = Column(String, nullable=True)  # ruta del GIF servido en /media
    source_id = Column(String, unique=True, nullable=True)  # id del ejercicio en la API


# Modelo de entrenamientos (el historial: lo que ya se ha hecho)
class Workout(Base):
    __tablename__ = "workouts"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String)
    description = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    user_id = Column(Integer, ForeignKey("users.id"))
    duration_minutes = Column(Integer, nullable=True)  # cuánto duró (si se sabe)
    # Rutina de la que salió (modo Entrenar). Si se borra la rutina, el entreno se queda en el historial
    routine_id = Column(Integer, ForeignKey("routines.id", ondelete="SET NULL"), nullable=True)

    user = relationship("User")
    # Las series hechas de verdad, en orden. Se borran con el entreno
    sets = relationship(
        "WorkoutSet",
        order_by="WorkoutSet.id",
        cascade="all, delete-orphan",
    )


# Una serie hecha en un entreno: el peso puede ser distinto en cada serie del mismo ejercicio
class WorkoutSet(Base):
    __tablename__ = "workout_sets"

    id = Column(Integer, primary_key=True, index=True)
    workout_id = Column(Integer, ForeignKey("workouts.id", ondelete="CASCADE"), nullable=False)
    # Si el admin borra el ejercicio del catálogo, el historial se conserva con su nombre
    exercise_id = Column(Integer, ForeignKey("exercises.id", ondelete="SET NULL"), nullable=True)
    exercise_name = Column(String, nullable=False)
    set_number = Column(Integer, nullable=False)  # 1, 2, 3… dentro de su ejercicio
    reps = Column(Integer, nullable=False)
    weight = Column(Float, nullable=True)  # kg; vacío = peso corporal


# Modelo de alimentos
class Food(Base):
    __tablename__ = "foods"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    calories = Column(Float)
    protein = Column(Float)
    carbohydrates = Column(Float)
    fats = Column(Float)
    # Nutrientes extra (por 100 g) y datos de Open Food Facts (ver app/services/alimentos_api.py).
    # Los alimentos creados a mano los dejan vacíos.
    sugars = Column(Float, nullable=True)
    fiber = Column(Float, nullable=True)
    saturated_fat = Column(Float, nullable=True)
    salt = Column(Float, nullable=True)
    brand = Column(String, nullable=True)
    barcode = Column(String, unique=True, nullable=True)  # código de barras del producto
    image_url = Column(String, nullable=True)  # foto del producto o ruta /media/alimentos/...
    # Grupo del alimento: "proteinas", "cereales", "legumbres", "lacteos", "frutas",
    # "verduras", "grasas" u "otros". Los alimentos básicos lo traen (alimentos_base.json)
    category = Column(String, nullable=True)


# Modelo de alimentos consumidos
class FoodEntry(Base):
    __tablename__ = "food_entries"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    food_id = Column(Integer, ForeignKey("foods.id"))
    quantity_g = Column(Float)
    calories_total = Column(Float)
    consumed_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")
    food = relationship("Food")

# Modelo de progreso físico
class Progress(Base):
    __tablename__ = "progress"

    id = Column(Integer, primary_key=True, index=True)
    weight = Column(EncryptedFloat)  # datos sensibles: se guardan cifrados
    height = Column(EncryptedFloat)
    created_at = Column(DateTime, default=datetime.utcnow)
    user_id = Column(Integer, ForeignKey("users.id"))

    user = relationship("User")


# Modelo de rutinas: un plan de entrenamiento con sus ejercicios y los días que toca
class Routine(Base):
    __tablename__ = "routines"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    # Días de la semana en que toca, como texto "1,4" (1 = lunes … 7 = domingo); "" = ninguno
    weekdays = Column(String, nullable=False, default="", server_default="")
    goal = Column(String, nullable=True)  # "fuerza", "hipertrofia", "resistencia" o sin objetivo
    created_at = Column(DateTime, default=datetime.utcnow)
    user_id = Column(Integer, ForeignKey("users.id"))

    user = relationship("User")
    # Los ejercicios van en orden y se borran con la rutina
    exercises = relationship(
        "RoutineExercise",
        order_by="RoutineExercise.position",
        cascade="all, delete-orphan",
    )


# Un ejercicio dentro de una rutina, con sus series, repeticiones, peso y descanso
class RoutineExercise(Base):
    __tablename__ = "routine_exercises"

    id = Column(Integer, primary_key=True, index=True)
    routine_id = Column(Integer, ForeignKey("routines.id", ondelete="CASCADE"), nullable=False)
    exercise_id = Column(Integer, ForeignKey("exercises.id"), nullable=False)
    position = Column(Integer, nullable=False, default=0)
    sets = Column(Integer, nullable=False)
    reps = Column(Integer, nullable=False)
    weight = Column(Float, nullable=True)  # kg; vacío = peso corporal
    rest_seconds = Column(Integer, nullable=True)

    exercise = relationship("Exercise")

    # Datos del ejercicio que la app necesita al pintar la rutina (no se guardan aquí)
    @property
    def exercise_name(self):
        return self.exercise.name if self.exercise else ""

    @property
    def muscle_group(self):
        return self.exercise.muscle_group if self.exercise else ""

    @property
    def gif_url(self):
        # Cada ejercicio de la rutina se pinta con SU imagen, no con una foto genérica del grupo
        return self.exercise.gif_url if self.exercise else None
