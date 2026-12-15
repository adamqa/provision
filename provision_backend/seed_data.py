"""Fill the local database with random test data. Run: python seed_data.py"""
import os
import random
from datetime import datetime, time, timedelta

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "provision_backend.settings")
django.setup()

from django.utils import timezone
from core.models import (Alerte, CompteurProduction, LigneProduction,
                         StatutLigne, Utilisateur)
from core.views import calculate_oee_metrics

DAYS = 90
PASSWORD = "test123"
TYPES = ["MACHINE", "MATERIEL", "QUALITE", "AUTRE"]
DESCRIPTIONS = {
    "MACHINE": ["Arrêt convoyeur", "Surchauffe moteur", "Capteur défaillant"],
    "MATERIEL": ["Rupture de composants", "Outil usé", "Bac vide"],
    "QUALITE": ["Défaut de sertissage", "Pièce hors tolérance"],
    "AUTRE": ["Besoin d'assistance", "Problème informatique"],
}


def user(email, nom, role, ligne=None):
    obj, _ = Utilisateur.objects.get_or_create(
        email=email,
        defaults={"nom": nom, "password": PASSWORD, "role": role,
                  "ligne_affectation": ligne})
    return obj


def add_alert(ligne, operateur, superviseur, start, statut):
    kind = random.choices(TYPES, weights=[45, 30, 18, 7])[0]
    taken = end = None
    if statut != "NOUVELLE":
        taken = min(start + timedelta(minutes=random.randint(1, 12)), timezone.now())
    if statut == "RESOLUE":
        end = min(taken + timedelta(minutes=random.randint(3, 45)), timezone.now())
    alert = Alerte.objects.create(
        ligne=ligne, type_alerte=kind, statut=statut, operateur=operateur,
        description=random.choice(DESCRIPTIONS[kind]),
        superviseur=superviseur if taken else None,
        timestamp_prise_en_charge=taken, timestamp_fin=end)
    # timestamp_debut is auto_now_add, so it must be set after creation
    Alerte.objects.filter(pk=alert.pk).update(timestamp_debut=start)


user("manager@test.com", "Manager", "MANAGER")
now = timezone.now()
today = now.date()
# Share of the shift already elapsed (shift is 01:00-08:00 in views.py)
elapsed = min(max((now.hour + now.minute / 60 - 1) / 7, 0.1), 1)

for i in range(1, 5):
    ligne, _ = LigneProduction.objects.get_or_create(
        nom=f"Ligne {i}",
        defaults={"objectif_journalier": random.choice([400, 500, 600]),
                  "oee_seuil_orange": 75, "oee_seuil_rouge": 60,
                  "cadence_theorique": random.randint(60, 90)})

    suffix = "" if i == 1 else str(i)
    sup = user(f"superviseur{suffix}@test.com", f"Superviseur {i}", "SUPERVISEUR", ligne)
    op = user(f"operateur{suffix}@test.com", f"Operateur {i}", "OPERATEUR", ligne)
    has_alerts = Alerte.objects.filter(ligne=ligne).exclude(type_alerte="PAUSE").exists()

    for d in range(DAYS - 1, -1, -1):
        day = today - timedelta(days=d)
        total = int(ligne.objectif_journalier * random.uniform(0.7, 1.05))
        if d == 0:
            total = int(total * elapsed)
        nok = int(total * random.uniform(0.01, 0.07))
        counter, _ = CompteurProduction.objects.update_or_create(
            ligne=ligne, date_periode=day,
            defaults={"pieces_ok": total - nok, "pieces_nok": nok, "superviseur": sup})
        stamp = timezone.make_aware(datetime.combine(day, time(8, 0)))
        if d == 0:
            stamp = now - timedelta(minutes=10)
        CompteurProduction.objects.filter(pk=counter.pk).update(timestamp_saisie=stamp)

        if d > 0 and not has_alerts:
            for _ in range(random.randint(0, 3)):
                start = timezone.make_aware(datetime.combine(
                    day, time(random.randint(1, 6), random.randint(0, 59))))
                add_alert(ligne, op, sup, start, "RESOLUE")

    if not has_alerts:
        # A few alerts for today, including active ones on lines 2 and 3
        add_alert(ligne, op, sup, now - timedelta(minutes=90), "RESOLUE")
        if i in (2, 3):
            add_alert(ligne, op, sup, now - timedelta(minutes=15),
                      "NOUVELLE" if i == 2 else "EN_COURS")

    m = calculate_oee_metrics(ligne)
    StatutLigne.objects.update_or_create(
        ligne=ligne,
        defaults={"etat": m["etat"], "oee_actuel": m["oee"],
                  "disponibilite": m["disponibilite"], "performance": m["performance"],
                  "qualite": m["qualite"], "alerte_active": m["alerte_active"]})
    print(f"{ligne.nom}: OK")

print(f"Done. {CompteurProduction.objects.count()} production records, "
      f"{Alerte.objects.count()} alerts.")
