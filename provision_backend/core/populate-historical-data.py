# populate_historical_data.py
# Script pour générer 30 jours de données historiques réalistes
# 
# Exécution: python manage.py shell < populate_historical_data.py
# Ou: python manage.py runscript populate_historical_data (si django-extensions installé)

import random
from datetime import datetime, timedelta, time
from decimal import Decimal
from django.utils import timezone
from core.models import (
    LigneProduction, Utilisateur, CompteurProduction, 
    Alerte, StatutLigne
)

print("=" * 80)
print("🏭 GÉNÉRATION DE DONNÉES HISTORIQUES - 30 JOURS")
print("=" * 80)

# ============================================
# CONFIGURATION
# ============================================

DAYS_TO_GENERATE = 30
SHIFT_START_HOUR = 8
SHIFT_END_HOUR = 16

# Distribution réaliste des types d'alertes (pour Pareto)
ALERT_TYPE_DISTRIBUTION = {
    'MACHINE': 0.35,    # 35% - Le plus fréquent (pannes)
    'QUALITE': 0.30,    # 30% - Problèmes qualité
    'MATERIEL': 0.20,   # 20% - Manque matière
    'AUTRE': 0.15       # 15% - Autres problèmes
}

# Profils de journées (pour variation réaliste)
DAY_PROFILES = {
    'excellent': {
        'production_rate': (0.95, 1.05),  # 95-105% de l'objectif
        'quality_rate': (0.97, 0.99),     # 97-99% qualité
        'alert_count': (0, 1),            # 0-1 alerte
        'tmr_range': (2, 5)               # TMR 2-5 minutes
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

# Distribution des profils (70% good/excellent, 30% average/poor)
DAY_PROFILE_WEIGHTS = {
    'excellent': 0.20,
    'good': 0.50,
    'average': 0.20,
    'poor': 0.10
}


# ============================================
# HELPER FUNCTIONS
# ============================================

def get_random_profile():
    """Sélectionne un profil de journée aléatoire"""
    profiles = list(DAY_PROFILE_WEIGHTS.keys())
    weights = list(DAY_PROFILE_WEIGHTS.values())
    return random.choices(profiles, weights=weights)[0]


def generate_production_for_day(ligne, date, profile_name):
    """Génère les données de production pour une journée"""
    profile = DAY_PROFILES[profile_name]
    
    # Calculer objectif partiel (8h de shift)
    objectif = ligne.objectif_journalier
    
    # Production réelle selon le profil
    production_rate = random.uniform(*profile['production_rate'])
    total_pieces = int(objectif * production_rate)
    
    # Qualité selon le profil
    quality_rate = random.uniform(*profile['quality_rate'])
    pieces_ok = int(total_pieces * quality_rate)
    pieces_nok = total_pieces - pieces_ok
    
    return pieces_ok, pieces_nok


def generate_alerts_for_day(ligne, date, profile_name, operateurs, superviseurs):
    """Génère les alertes pour une journée"""
    profile = DAY_PROFILES[profile_name]
    
    # Nombre d'alertes selon le profil
    alert_count = random.randint(*profile['alert_count'])
    
    alerts_created = []
    
    for i in range(alert_count):
        # Type d'alerte selon distribution Pareto
        alert_types = list(ALERT_TYPE_DISTRIBUTION.keys())
        alert_weights = list(ALERT_TYPE_DISTRIBUTION.values())
        type_alerte = random.choices(alert_types, weights=alert_weights)[0]
        
        # Heure aléatoire pendant le shift
        hour = random.randint(SHIFT_START_HOUR, SHIFT_END_HOUR - 1)
        minute = random.randint(0, 59)
        timestamp_debut = timezone.make_aware(
            datetime.combine(date, time(hour, minute))
        )
        
        # TMR (Time Mean Response) selon le profil
        tmr_minutes = random.randint(*profile['tmr_range'])
        timestamp_prise_en_charge = timestamp_debut + timedelta(minutes=tmr_minutes)
        
        # TMDR (Time Mean Down Resolution) - temps de résolution
        tmdr_minutes = random.randint(5, 30)
        timestamp_fin = timestamp_prise_en_charge + timedelta(minutes=tmdr_minutes)
        
        # Sélectionner opérateur et superviseur aléatoires
        operateur = random.choice(operateurs)
        superviseur = random.choice(superviseurs)
        
        # Descriptions variées
        descriptions = {
            'MACHINE': [
                'Arrêt convoyeur', 
                'Panne moteur', 
                'Problème pneumatique',
                'Capteur défaillant'
            ],
            'QUALITE': [
                'Défaut pièce détecté', 
                'Non-conformité dimensionnelle',
                'Problème finition',
                'Contrôle qualité échoué'
            ],
            'MATERIEL': [
                'Manque matière première',
                'Stock insuffisant',
                'Retard livraison',
                'Composant manquant'
            ],
            'AUTRE': [
                'Intervention maintenance',
                'Changement série',
                'Formation opérateur',
                'Autre incident'
            ]
        }
        
        description = random.choice(descriptions.get(type_alerte, ['Incident']))
        
        # Créer l'alerte (toutes résolues pour historique)
        alert = Alerte.objects.create(
            ligne=ligne,
            type_alerte=type_alerte,
            description=description,
            statut='RESOLUE',
            timestamp_debut=timestamp_debut,
            timestamp_prise_en_charge=timestamp_prise_en_charge,
            timestamp_fin=timestamp_fin,
            operateur=operateur,
            superviseur=superviseur
        )
        
        alerts_created.append({
            'type': type_alerte,
            'tmr': tmr_minutes,
            'tmdr': tmdr_minutes
        })
    
    return alerts_created


# ============================================
# MAIN GENERATION LOGIC
# ============================================

def main():
    # Vérifier que les données de base existent
    lignes = LigneProduction.objects.all()
    if not lignes.exists():
        print("❌ Aucune ligne de production trouvée!")
        print("   Créez d'abord des lignes via l'admin Django.")
        return
    
    operateurs = Utilisateur.objects.filter(role='OPERATEUR')
    superviseurs = Utilisateur.objects.filter(role='SUPERVISEUR')
    
    if not operateurs.exists() or not superviseurs.exists():
        print("❌ Manque d'utilisateurs (opérateurs ou superviseurs)!")
        print("   Créez des utilisateurs via l'admin Django.")
        return
    
    print(f"\n✅ Lignes trouvées: {lignes.count()}")
    print(f"✅ Opérateurs: {operateurs.count()}")
    print(f"✅ Superviseurs: {superviseurs.count()}")
    print(f"\n🔄 Génération de {DAYS_TO_GENERATE} jours de données...\n")
    
    # Date de début (il y a 30 jours)
    end_date = timezone.now().date()
    start_date = end_date - timedelta(days=DAYS_TO_GENERATE - 1)
    
    total_production_entries = 0
    total_alerts = 0
    alert_type_stats = {k: 0 for k in ALERT_TYPE_DISTRIBUTION.keys()}
    
    # Pour chaque ligne
    for ligne in lignes:
        print(f"\n📊 Traitement: {ligne.nom}")
        print("-" * 60)
        
        ligne_operateurs = operateurs.filter(ligne_affectation=ligne)
        ligne_superviseurs = superviseurs.filter(ligne_affectation=ligne)
        
        # Si pas d'utilisateurs assignés à cette ligne, utiliser tous
        if not ligne_operateurs.exists():
            ligne_operateurs = operateurs
        if not ligne_superviseurs.exists():
            ligne_superviseurs = superviseurs
        
        # Pour chaque jour
        current_date = start_date
        for day_num in range(DAYS_TO_GENERATE):
            # Sélectionner profil de journée
            profile_name = get_random_profile()
            
            # Générer production
            pieces_ok, pieces_nok = generate_production_for_day(
                ligne, current_date, profile_name
            )
            
            # Créer entrée CompteurProduction
            compteur, created = CompteurProduction.objects.get_or_create(
                ligne=ligne,
                date_periode=current_date,
                defaults={
                    'pieces_ok': pieces_ok,
                    'pieces_nok': pieces_nok,
                    'superviseur': random.choice(ligne_superviseurs),
                    'timestamp_saisie': timezone.make_aware(
                        datetime.combine(current_date, time(15, 30))  # 15h30
                    )
                }
            )
            
            if created:
                total_production_entries += 1
            
            # Générer alertes
            alerts = generate_alerts_for_day(
                ligne, current_date, profile_name,
                ligne_operateurs, ligne_superviseurs
            )
            
            total_alerts += len(alerts)
            
            # Statistiques par type
            for alert in alerts:
                alert_type_stats[alert['type']] += 1
            
            # Affichage compact
            total = pieces_ok + pieces_nok
            quality = (pieces_ok / total * 100) if total > 0 else 100
            emoji = "🟢" if profile_name in ['excellent', 'good'] else "🟠" if profile_name == 'average' else "🔴"
            
            print(f"  {emoji} Jour {day_num+1:2d} ({current_date}): "
                  f"{total:3d} pcs (Q:{quality:.1f}%) | "
                  f"{len(alerts)} alertes | "
                  f"Profil: {profile_name}")
            
            current_date += timedelta(days=1)
        
        print(f"\n  ✅ {ligne.nom}: {DAYS_TO_GENERATE} jours générés")
    
    # Résumé final
    print("\n" + "=" * 80)
    print("📈 RÉSUMÉ GÉNÉRATION")
    print("=" * 80)
    print(f"✅ Entrées de production créées: {total_production_entries}")
    print(f"✅ Alertes créées: {total_alerts}")
    print(f"\n📊 Répartition des alertes (Pareto):")
    
    # Trier par fréquence pour Pareto
    sorted_types = sorted(
        alert_type_stats.items(),
        key=lambda x: x[1],
        reverse=True
    )
    
    cumulative = 0
    for alert_type, count in sorted_types:
        percentage = (count / total_alerts * 100) if total_alerts > 0 else 0
        cumulative += percentage
        bar = "█" * int(percentage / 2)
        print(f"  {alert_type:10s} {bar:20s} {count:3d} ({percentage:5.1f}%) | Cumul: {cumulative:.1f}%")
    
    print(f"\n✅ Données historiques générées avec succès!")
    print(f"📅 Période: {start_date} → {end_date}")
    print(f"\n💡 Vous pouvez maintenant tester la page Statistics!")


# ============================================
# EXÉCUTION
# ============================================

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n❌ Erreur lors de la génération: {str(e)}")
        import traceback
        traceback.print_exc()
