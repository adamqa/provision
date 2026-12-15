import random
from datetime import datetime, timedelta, time
from django.core.management.base import BaseCommand
from django.utils import timezone
from core.models import (
    LigneProduction, Utilisateur, CompteurProduction,
    Alerte
)

DAYS_TO_GENERATE = 30
SHIFT_START_HOUR = 8
SHIFT_END_HOUR = 16

ALERT_TYPE_DISTRIBUTION = {
    'MACHINE': 0.35,
    'QUALITE': 0.30,
    'MATERIEL': 0.20,
    'AUTRE': 0.15
}

DAY_PROFILES = {
    'excellent': {
        'production_rate': (0.95, 1.05),
        'quality_rate': (0.97, 0.99),
        'alert_count': (0, 1),
        'tmr_range': (2, 5)
    },
    'good': {
        'production_rate': (0.85, 0.95),
        'quality_rate': (0.94, 0.97),
        'alert_count': (1, 2),
        'tmr_range': (3, 8)
    },
    'average': {
        'production_rate': (0.75, 0.85),
        'quality_rate': (0.90, 0.94),
        'alert_count': (2, 3),
        'tmr_range': (5, 12)
    },
    'poor': {
        'production_rate': (0.60, 0.75),
        'quality_rate': (0.85, 0.90),
        'alert_count': (3, 5),
        'tmr_range': (8, 20)
    }
}

DAY_PROFILE_WEIGHTS = {
    'excellent': 0.20,
    'good': 0.50,
    'average': 0.20,
    'poor': 0.10
}

def get_random_profile():
    return random.choices(
        list(DAY_PROFILE_WEIGHTS.keys()),
        weights=list(DAY_PROFILE_WEIGHTS.values())
    )[0]

class Command(BaseCommand):

    help = "Génère 30 jours de données historiques de production"

    def handle(self, *args, **options):

        lignes = LigneProduction.objects.all()
        if not lignes.exists():
            self.stdout.write(self.style.ERROR("Aucune ligne trouvée"))
            return

        operateurs = Utilisateur.objects.filter(role='OPERATEUR')
        superviseurs = Utilisateur.objects.filter(role='SUPERVISEUR')

        if not operateurs.exists() or not superviseurs.exists():
            self.stdout.write(self.style.ERROR("Utilisateurs manquants"))
            return

        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=DAYS_TO_GENERATE - 1)

        for ligne in lignes:
            current_date = start_date

            for _ in range(DAYS_TO_GENERATE):
                profile = get_random_profile()

                objectif = ligne.objectif_journalier
                rate = random.uniform(*DAY_PROFILES[profile]['production_rate'])
                total = int(objectif * rate)

                quality = random.uniform(*DAY_PROFILES[profile]['quality_rate'])
                ok = int(total * quality)
                nok = total - ok

                CompteurProduction.objects.get_or_create(
                    ligne=ligne,
                    date_periode=current_date,
                    defaults={
                        'pieces_ok': ok,
                        'pieces_nok': nok,
                        'superviseur': random.choice(superviseurs),
                        'timestamp_saisie': timezone.make_aware(
                            datetime.combine(current_date, time(15, 30))
                        )
                    }
                )

                current_date += timedelta(days=1)

        self.stdout.write(self.style.SUCCESS("Données générées avec succès"))
