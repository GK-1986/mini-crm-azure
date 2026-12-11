"""Administration : santé de la base et données de démo."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import demo_data
from app import models as m
from app.auth import Principal, Roles, require_roles
from app.db import Base, check_database, get_db, get_engine

router = APIRouter(prefix="/api/admin", tags=["Administration"])
admin = require_roles(Roles.ADMIN)


@router.get("/health/db", summary="Vérifier la connexion à la base")
def health_db(_: Principal = Depends(admin)) -> dict:
    try:
        return {"database": check_database()}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, f"Base de données injoignable : {exc.__class__.__name__}") from exc


@router.post("/donnees-demo", summary="Charger le jeu de données de démo")
def charger_donnees_demo(
    reinitialiser: bool = Query(False, description="true : EFFACE toutes les données avant de recharger"),
    db: Session = Depends(get_db),
    _: Principal = Depends(admin),
) -> dict:
    if reinitialiser:
        db.close()
        engine = get_engine()
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
    elif db.scalar(select(func.count()).select_from(m.Societe)):
        raise HTTPException(409, "La base contient déjà des sociétés. Utilisez reinitialiser=true pour tout effacer.")
    return {"charge": demo_data.charger(db)}
