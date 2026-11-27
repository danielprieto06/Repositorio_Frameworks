from collections import Counter, defaultdict
from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.security import get_current_user, require_admin

router = APIRouter(
    prefix="/stats",
    tags=["Estadísticas"]
)

# Objetivo orientativo de calorías diarias (el mismo que muestra la app)
OBJETIVO_KCAL = 2000


# Resumen de los últimos días: junta datos de comidas, entrenamientos y progreso.
# Los cálculos se hacen aquí, en Python, porque el peso y la altura están cifrados
# en la base de datos y PostgreSQL no puede operar con ellos.
@router.get("/summary")
def resumen(
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
    usuario_actual: str = Depends(get_current_user)
):
    user_id = int(usuario_actual)

    # Las fechas se guardan en UTC (datetime.utcnow), igual que en /food-entries/daily-summary
    hoy = datetime.now(timezone.utc).date()
    desde = hoy - timedelta(days=days - 1)
    inicio = datetime.combine(desde, time.min)
    dias = [desde + timedelta(days=i) for i in range(days)]

    # ---------- Comidas ----------
    comidas = (
        db.query(models.FoodEntry)
        .filter(
            models.FoodEntry.user_id == user_id,
            models.FoodEntry.consumed_at >= inicio,
        )
        .all()
    )

    kcal_por_dia = defaultdict(float)
    macros = {"proteinas": 0.0, "carbohidratos": 0.0, "grasas": 0.0}
    alimentos = Counter()
    kcal_por_alimento = defaultdict(float)

    for comida in comidas:
        kcal_por_dia[comida.consumed_at.date()] += comida.calories_total or 0
        if comida.food:
            factor = comida.quantity_g / 100
            macros["proteinas"] += comida.food.protein * factor
            macros["carbohidratos"] += comida.food.carbohydrates * factor
            macros["grasas"] += comida.food.fats * factor
            alimentos[comida.food.name] += 1
            kcal_por_alimento[comida.food.name] += comida.calories_total or 0

    dias_con_comidas = len(kcal_por_dia) or 1  # medias por día registrado
    total_kcal = sum(kcal_por_dia.values())

    # ---------- Entrenamientos ----------
    entrenos = (
        db.query(models.Workout)
        .filter(models.Workout.user_id == user_id)
        .all()
    )
    entrenos_por_dia = Counter(e.created_at.date() for e in entrenos if e.created_at)

    # Racha: días seguidos con algún entrenamiento, contando desde hoy (o desde ayer
    # si hoy todavía no se ha entrenado)
    racha = 0
    dia = hoy if entrenos_por_dia[hoy] else hoy - timedelta(days=1)
    while entrenos_por_dia[dia]:
        racha += 1
        dia -= timedelta(days=1)

    # ---------- Peso (se descifra al leerlo) ----------
    mediciones = (
        db.query(models.Progress)
        .filter(models.Progress.user_id == user_id)
        .order_by(models.Progress.created_at)
        .all()
    )
    serie = [
        {
            "fecha": m.created_at.date().isoformat(),
            "peso": round(m.weight, 1),
            "imc": round(m.weight / (m.height / 100) ** 2, 1),
        }
        for m in mediciones
        if m.created_at and m.created_at >= inicio
    ]
    actual = mediciones[-1].weight if mediciones else None

    return {
        "dias": days,
        "desde": desde.isoformat(),
        "hasta": hoy.isoformat(),
        "calorias": {
            "por_dia": [
                # .get: leer un defaultdict con [] crearía la clave y falsearía los días registrados
                {"fecha": d.isoformat(), "kcal": round(kcal_por_dia.get(d, 0), 1)} for d in dias
            ],
            "total": round(total_kcal, 1),
            "media": round(total_kcal / dias_con_comidas, 1),
            "objetivo": OBJETIVO_KCAL,
            "dias_registrados": len(kcal_por_dia),
        },
        "macros_media": {
            nombre: round(valor / dias_con_comidas, 1) for nombre, valor in macros.items()
        },
        "entrenamientos": {
            "por_dia": [
                {"fecha": d.isoformat(), "cantidad": entrenos_por_dia[d]} for d in dias
            ],
            "total": sum(entrenos_por_dia[d] for d in dias),
            "dias_activos": sum(1 for d in dias if entrenos_por_dia[d]),
            "racha": racha,
        },
        "peso": {
            "serie": serie,
            "actual": None if actual is None else round(actual, 1),
            "diferencia": (
                round(serie[-1]["peso"] - serie[0]["peso"], 1) if len(serie) >= 2 else None
            ),
        },
        "top_alimentos": [
            {"nombre": nombre, "veces": veces, "kcal": round(kcal_por_alimento[nombre], 1)}
            for nombre, veces in alimentos.most_common(5)
        ],
    }


# ==============================
# PANEL DEL ADMINISTRADOR
# ==============================

# Estado de la app para el administrador: cuentas, actividad de la última semana, lo más
# usado y la "salud" del catálogo (qué falta por completar). Solo cuenta registros: no
# descifra ni enseña datos de salud de nadie.
@router.get("/admin")
def resumen_admin(
    db: Session = Depends(get_db),
    administrador: models.User = Depends(require_admin)
):
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    hoy = ahora.date()
    hace_7 = datetime.combine(hoy - timedelta(days=6), time.min)
    dias = [hoy - timedelta(days=6 - i) for i in range(7)]

    # ---------- Cuentas ----------
    usuarios = db.query(models.User).all()
    comidas = db.query(models.FoodEntry).filter(models.FoodEntry.consumed_at >= hace_7).all()
    entrenos = db.query(models.Workout).filter(models.Workout.created_at >= hace_7).all()
    activos = {c.user_id for c in comidas} | {e.user_id for e in entrenos}

    # ---------- Actividad por día (comidas + entrenos registrados) ----------
    por_dia = Counter()
    for registro in [c.consumed_at for c in comidas] + [e.created_at for e in entrenos]:
        por_dia[registro.date()] += 1

    # ---------- Lo más usado ----------
    veces_alimento = Counter(c.food_id for c in comidas)
    alimentos = {f.id: f for f in db.query(models.Food).filter(models.Food.id.in_(veces_alimento)).all()}
    top_alimentos = [
        {"nombre": alimentos[i].name, "veces": n, "image_url": alimentos[i].image_url,
         "category": alimentos[i].category, "producto": alimentos[i].barcode is not None}
        for i, n in veces_alimento.most_common(5) if i in alimentos
    ]
    en_rutinas = Counter(r.exercise_id for r in db.query(models.RoutineExercise).all())
    ejercicios = {e.id: e for e in db.query(models.Exercise).filter(models.Exercise.id.in_(en_rutinas)).all()}
    top_ejercicios = [
        {"nombre": ejercicios[i].name, "rutinas": n, "gif_url": ejercicios[i].gif_url}
        for i, n in en_rutinas.most_common(5) if i in ejercicios
    ]

    # ---------- Catálogo ----------
    catalogo = db.query(models.Food).all()
    todos_ejercicios = db.query(models.Exercise).all()

    return {
        "usuarios": {
            "total": len(usuarios),
            "admins": sum(u.role == "admin" for u in usuarios),
            "nuevos_7d": sum(1 for u in usuarios if u.created_at and u.created_at >= hace_7),
            "activos_7d": len(activos),
        },
        "actividad": {
            "comidas_7d": len(comidas),
            "entrenos_7d": len(entrenos),
            "rutinas": db.query(models.Routine).count(),
            "por_dia": [{"fecha": d.isoformat(), "registros": por_dia[d]} for d in dias],
        },
        "top_alimentos": top_alimentos,
        "top_ejercicios": top_ejercicios,
        "catalogo": {
            "alimentos": len(catalogo),
            "basicos": sum(1 for f in catalogo if f.category and not f.barcode),
            "open_food_facts": sum(1 for f in catalogo if f.barcode),
            "sin_foto": sum(1 for f in catalogo if not f.image_url),
            "ejercicios": len(todos_ejercicios),
            "sin_gif": sum(1 for e in todos_ejercicios if not e.gif_url),
        },
    }
