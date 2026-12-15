# views.py - VERSION COMPLÈTE AVEC OEE ADAPTÉ AU TEMPS RÉEL

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone
from django.db.models import Sum
from datetime import datetime, timedelta
from decimal import Decimal
from .models import Utilisateur, Alerte, StatutLigne, LigneProduction, CompteurProduction
from .serializers import (
    LoginSerializer, UserSerializer, AlerteSerializer,
    CreateAlerteSerializer, StatutLigneSerializer, CountingInputSerializer
)


# ============================================
# CONFIGURATION SHIFT (À ADAPTER SELON VOTRE USINE)
# ============================================

SHIFT_START_HOUR = 1  # Début du shift (8h du matin)
SHIFT_END_HOUR =  8   # Fin du shift (16h = 4pm)
SHIFT_DURATION_HOURS = SHIFT_END_HOUR - SHIFT_START_HOUR  # 8 heures


# ============================================
# HELPER FUNCTIONS - OEE CALCULATION
# ============================================

def calculate_oee_metrics(ligne, today=None):
    """
    Calcule l'OEE et ses composantes de manière ADAPTÉE AU TEMPS RÉEL
    
    OEE = Disponibilité × Performance × Qualité
    
    - Disponibilité: 100% si pas d'alerte, 85% si alerte machine/matériel, 0% si pause
    - Performance: (Total_pieces / Objectif_partiel_temps_réel) × 100
    - Qualité: (Pieces_OK / Total_pieces) × 100
    
    Cette méthode calcule un objectif partiel basé sur le temps écoulé depuis
    le début du shift, ce qui donne un OEE réaliste tout au long de la journée.
    """
    if today is None:
        today = timezone.now().date()
    
    # Get today's production
    production = CompteurProduction.objects.filter(
        ligne=ligne,
        date_periode=today
    ).aggregate(
        total_ok=Sum('pieces_ok'),
        total_nok=Sum('pieces_nok')
    )
    
    pieces_ok = production['total_ok'] or 0
    pieces_nok = production['total_nok'] or 0
    total_pieces = pieces_ok + pieces_nok
    
    # ==========================================
    # 1. QUALITÉ
    # ==========================================
    qualite = Decimal(pieces_ok) / Decimal(total_pieces) * 100 if total_pieces > 0 else Decimal(100)
    
    # ==========================================
    # 2. PERFORMANCE (ADAPTÉ AU TEMPS RÉEL)
    # ==========================================
    now = timezone.now()
    current_hour = now.hour
    current_minute = now.minute
    
    # Calculer les heures écoulées depuis le début du shift
    if SHIFT_START_HOUR <= current_hour < SHIFT_END_HOUR:
        # On est dans le shift actif
        heures_ecoulees = (current_hour - SHIFT_START_HOUR) + (current_minute / 60.0)
    elif current_hour >= SHIFT_END_HOUR:
        # Shift terminé - utiliser la durée totale
        heures_ecoulees = SHIFT_DURATION_HOURS
    else:
        # Avant le début du shift
        heures_ecoulees = 0
    
    # Calculer l'objectif partiel basé sur le temps écoulé
    # Exemple: Si objectif = 500 pcs/jour sur 8h, et 2h écoulées
    # → objectif_partiel = (500 / 8) × 2 = 125 pièces
    if heures_ecoulees > 0:
        objectif_partiel = (ligne.objectif_journalier / SHIFT_DURATION_HOURS) * heures_ecoulees
    else:
        objectif_partiel = 1  # Éviter division par zéro
    
    # Performance = production réelle vs objectif partiel
    if objectif_partiel > 0:
        performance = min(
            (Decimal(total_pieces) / Decimal(objectif_partiel)) * 100,
            Decimal(100)  # Plafonné à 100%
        )
    else:
        performance = Decimal(0)
    
    # ==========================================
    # 3. DISPONIBILITÉ
    # ==========================================
    active_alerts = Alerte.objects.filter(
        ligne=ligne,
        statut__in=['NOUVELLE', 'EN_COURS']
    )
    
    # Check if line is paused
    pause_alert = active_alerts.filter(type_alerte='PAUSE').first()
    if pause_alert:
        disponibilite = Decimal(0)  # 0% disponibilité si en pause
        etat = 'GRIS'
    elif active_alerts.filter(type_alerte__in=['MACHINE', 'MATERIEL']).exists():
        disponibilite = Decimal(85)  # 85% si problème machine/matériel
        etat = 'ROUGE'
    else:
        disponibilite = Decimal(100)  # 100% disponibilité normale
        
        # Determine color based on OEE thresholds
        oee_temp = (disponibilite * performance * qualite) / Decimal(10000)
        if oee_temp >= ligne.oee_seuil_orange:
            etat = 'VERT'
        elif oee_temp >= ligne.oee_seuil_rouge:
            etat = 'ORANGE'
        else:
            etat = 'ROUGE'
    
    # ==========================================
    # CALCUL FINAL OEE
    # ==========================================
    oee = (disponibilite * performance * qualite) / Decimal(10000)
    
    # Calculer aussi la progression journalière (pour info)
    progression_journaliere = (Decimal(total_pieces) / Decimal(ligne.objectif_journalier) * 100) if ligne.objectif_journalier > 0 else Decimal(0)
    
    return {
        'oee': oee,
        'disponibilite': disponibilite,
        'performance': performance,
        'qualite': qualite,
        'etat': etat,
        'total_ok': pieces_ok,
        'total_nok': pieces_nok,
        'total_pieces': total_pieces,
        'alerte_active': active_alerts.exists(),
        'en_pause': pause_alert is not None,
        'objectif_partiel': float(objectif_partiel),
        'heures_ecoulees': float(heures_ecoulees),
        'progression_journaliere': float(progression_journaliere)
    }


def format_elapsed_time_mmss(timestamp_debut):
    """
    Formate le temps écoulé en MM:SS
    """
    elapsed = timezone.now() - timestamp_debut
    total_seconds = int(elapsed.total_seconds())
    minutes = total_seconds // 60
    seconds = total_seconds % 60
    return f"{minutes:02d}:{seconds:02d}"


# ============================================
# AUTHENTICATION & LOGIN
# ============================================

class LoginView(APIView):
    """
    POST /api/login/
    Authentification des utilisateurs
    """
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid data", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST
            )

        email = serializer.validated_data["email"]
        password = serializer.validated_data["password"]

        try:
            user = Utilisateur.objects.get(email=email)
        except Utilisateur.DoesNotExist:
            return Response(
                {"error": "User not found"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Plain text password comparison (PROTOTYPE ONLY - use hashing in production)
        if user.password != password:
            return Response(
                {"error": "Invalid password"},
                status=status.HTTP_400_BAD_REQUEST
            )

        token = f"proto_token_{user.id}"

        return Response(
            {
                "token": token,
                "user": UserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )


# ============================================
# OPERATOR ENDPOINTS
# ============================================

class OperatorLineStatusView(APIView):
    """
    GET /api/operator/line-status/
    Retourne le statut de la ligne assignée à l'opérateur
    """
    def get(self, request):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Invalid token"}, status=status.HTTP_401_UNAUTHORIZED)
        
        if user.role != 'OPERATEUR':
            return Response({"error": "Only operators can access this endpoint"}, status=status.HTTP_403_FORBIDDEN)
        
        if not user.ligne_affectation:
            return Response({"error": "No assigned production line"}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            statut = StatutLigne.objects.get(ligne=user.ligne_affectation)
            serializer = StatutLigneSerializer(statut)
            return Response(serializer.data, status=status.HTTP_200_OK)
        except StatutLigne.DoesNotExist:
            # Create initial status if it doesn't exist
            statut = StatutLigne.objects.create(
                ligne=user.ligne_affectation,
                etat='VERT',
                oee_actuel=0.00,
                disponibilite=0.00,
                performance=0.00,
                qualite=0.00,
                alerte_active=False
            )
            serializer = StatutLigneSerializer(statut)
            return Response(serializer.data, status=status.HTTP_200_OK)


class CreateAlerteView(APIView):
    """
    POST /api/operator/alerts/
    Crée une nouvelle alerte depuis l'opérateur
    
    Body: {
        "type_alerte": "QUALITE",  // QUALITE, MACHINE, MATERIEL, AUTRE
        "description": "Description optionnelle"
    }
    """
    def post(self, request):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Invalid token"}, status=status.HTTP_401_UNAUTHORIZED)
        
        if user.role != 'OPERATEUR':
            return Response({"error": "Only operators can create alerts"}, status=status.HTTP_403_FORBIDDEN)
        
        if not user.ligne_affectation:
            return Response({"error": "No assigned production line"}, status=status.HTTP_400_BAD_REQUEST)
        
        serializer = CreateAlerteSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid data", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Create the alert
        alerte = Alerte.objects.create(
            ligne=user.ligne_affectation,
            type_alerte=serializer.validated_data['type_alerte'],
            description=serializer.validated_data.get('description', ''),
            statut='NOUVELLE',
            operateur=user,
            timestamp_debut=timezone.now()
        )
        
        # Recalculate OEE and update status
        metrics = calculate_oee_metrics(user.ligne_affectation)
        statut, _ = StatutLigne.objects.get_or_create(ligne=user.ligne_affectation)
        statut.etat = metrics['etat']
        statut.oee_actuel = metrics['oee']
        statut.disponibilite = metrics['disponibilite']
        statut.performance = metrics['performance']
        statut.qualite = metrics['qualite']
        statut.alerte_active = True
        statut.save()
        
        print(f"✅ Alert created: {alerte.type_alerte} on {alerte.ligne.nom} by {user.nom}")
        
        return Response(
            {
                "message": "Alerte créée avec succès",
                "alerte": AlerteSerializer(alerte).data
            },
            status=status.HTTP_201_CREATED
        )


# ============================================
# SUPERVISOR - PAUSE MANAGEMENT
# ============================================

class TogglePauseView(APIView):
    """
    POST /api/supervisor/pause/toggle/
    Démarre ou arrête une pause sur la ligne du superviseur
    """
    def post(self, request):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Non authentifié"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Token invalide"}, status=status.HTTP_401_UNAUTHORIZED)
        
        if user.role != 'SUPERVISEUR':
            return Response({"error": "Seuls les superviseurs peuvent gérer les pauses"}, status=status.HTTP_403_FORBIDDEN)
        
        if not user.ligne_affectation:
            return Response({"error": "Pas de ligne assignée"}, status=status.HTTP_400_BAD_REQUEST)
        
        ligne = user.ligne_affectation
        
        # Check if there's an active pause
        active_pause = Alerte.objects.filter(
            ligne=ligne,
            type_alerte='PAUSE',
            statut='EN_COURS'
        ).first()
        
        if active_pause:
            # END PAUSE
            active_pause.statut = 'RESOLUE'
            active_pause.timestamp_fin = timezone.now()
            active_pause.superviseur = user
            active_pause.save()
            
            # Recalculate OEE
            metrics = calculate_oee_metrics(ligne)
            statut, _ = StatutLigne.objects.get_or_create(ligne=ligne)
            statut.etat = metrics['etat']
            statut.oee_actuel = metrics['oee']
            statut.disponibilite = metrics['disponibilite']
            statut.performance = metrics['performance']
            statut.qualite = metrics['qualite']
            statut.alerte_active = metrics['alerte_active']
            statut.save()
            
            elapsed_time = format_elapsed_time_mmss(active_pause.timestamp_debut)
            
            print(f"✅ Pause terminée: {ligne.nom} | Durée: {elapsed_time}")
            
            return Response(
                {
                    "message": "Pause terminée",
                    "action": "resume",
                    "pause_duration": elapsed_time,
                    "etat": metrics['etat']
                },
                status=status.HTTP_200_OK
            )
        else:
            # START PAUSE
            pause = Alerte.objects.create(
                ligne=ligne,
                type_alerte='PAUSE',
                description='Pause planifiée',
                statut='EN_COURS',
                operateur=user,  # Superviseur acts as operateur for pause
                superviseur=user,
                timestamp_debut=timezone.now(),
                timestamp_prise_en_charge=timezone.now()
            )
            
            # Update line status to GRIS with 0% availability
            statut, _ = StatutLigne.objects.get_or_create(ligne=ligne)
            statut.etat = 'GRIS'
            statut.alerte_active = True
            statut.disponibilite = Decimal(0)
            statut.save()
            
            print(f"⏸ Pause démarrée: {ligne.nom}")
            
            return Response(
                {
                    "message": "Pause démarrée",
                    "action": "pause",
                    "pause_id": pause.id
                },
                status=status.HTTP_201_CREATED
            )


# ============================================
# SUPERVISOR - COUNTING
# ============================================

class SupervisorCountingView(APIView):
    """
    POST /api/supervisor/counting/
    Enregistre les pièces OK/NOK et met à jour l'OEE en temps réel
    
    Body: {
        "pieces_ok": 145,
        "pieces_nok": 10
    }
    """
    
    def post(self, request):
        # Authentication
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Non authentifié"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Token invalide"}, status=status.HTTP_401_UNAUTHORIZED)
        
        if user.role != 'SUPERVISEUR':
            return Response({"error": "Seuls les superviseurs peuvent enregistrer la production"}, status=status.HTTP_403_FORBIDDEN)
        
        if not user.ligne_affectation:
            return Response({"error": "Pas de ligne assignée"}, status=status.HTTP_400_BAD_REQUEST)
        
        ligne = user.ligne_affectation
        
        # Validate input data
        serializer = CountingInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Données invalides", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        pieces_ok = serializer.validated_data['pieces_ok']
        pieces_nok = serializer.validated_data['pieces_nok']
        
        # Rate limiting check (max 1 entry per 5 minutes)
        today = timezone.now().date()
        five_minutes_ago = timezone.now() - timedelta(minutes=5)
        
        try:
            compteur_check = CompteurProduction.objects.get(ligne=ligne, date_periode=today)
            if compteur_check.timestamp_saisie >= five_minutes_ago:
                return Response(
                    {"error": "Veuillez attendre 5 minutes entre chaque saisie"},
                    status=status.HTTP_429_TOO_MANY_REQUESTS
                )
        except CompteurProduction.DoesNotExist:
            pass  # First entry of the day
        
        # Get or create today's compteur (unique per line per day)
        compteur, created = CompteurProduction.objects.get_or_create(
            ligne=ligne,
            date_periode=today,
            defaults={
                'pieces_ok': 0,
                'pieces_nok': 0,
                'superviseur': user,
                'timestamp_saisie': timezone.now()
            }
        )
        
        # Validation: total pieces shouldn't exceed 150% of daily objective
        future_total = compteur.pieces_ok + compteur.pieces_nok + pieces_ok + pieces_nok
        max_allowed = ligne.objectif_journalier * 1.5
        
        if future_total > max_allowed:
            return Response(
                {
                    "error": f"Total journalier dépasserait 150% de l'objectif",
                    "detail": f"Actuel: {compteur.pieces_ok + compteur.pieces_nok}, Ajout: {pieces_ok + pieces_nok}, Max: {int(max_allowed)}"
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Add new pieces to existing totals
        compteur.pieces_ok += pieces_ok
        compteur.pieces_nok += pieces_nok
        compteur.superviseur = user
        compteur.timestamp_saisie = timezone.now()
        compteur.save()
        
        # Calculate updated metrics using TIME-AWARE OEE
        metrics = calculate_oee_metrics(ligne, today)
        
        # Update StatutLigne
        statut, _ = StatutLigne.objects.get_or_create(ligne=ligne)
        statut.etat = metrics['etat']
        statut.oee_actuel = metrics['oee']
        statut.disponibilite = metrics['disponibilite']
        statut.performance = metrics['performance']
        statut.qualite = metrics['qualite']
        statut.alerte_active = metrics['alerte_active']
        statut.save()
        
        print(f"✅ Production enregistrée: {ligne.nom} | OK: +{pieces_ok} | NOK: +{pieces_nok} | OEE: {metrics['oee']:.2f}% | Heures écoulées: {metrics['heures_ecoulees']:.1f}h")
        
        return Response(
            {
                "message": "Données enregistrées avec succès",
                "compteur": {
                    "pieces_ok": pieces_ok,
                    "pieces_nok": pieces_nok,
                    "timestamp": compteur.timestamp_saisie.isoformat()
                },
                "metrics": {
                    "total_ok": metrics['total_ok'],
                    "total_nok": metrics['total_nok'],
                    "taux_qualite": float(metrics['qualite'].quantize(Decimal('0.01'))),
                    "performance": float(metrics['performance'].quantize(Decimal('0.01'))),
                    "disponibilite": float(metrics['disponibilite'].quantize(Decimal('0.01'))),
                    "oee": float(metrics['oee'].quantize(Decimal('0.01'))),
                    "etat": metrics['etat'],
                    "objectif": ligne.objectif_journalier,
                    "objectif_partiel": metrics['objectif_partiel'],
                    "heures_ecoulees": metrics['heures_ecoulees'],
                    "progression": float(metrics['progression_journaliere'])
                }
            },
            status=status.HTTP_201_CREATED
        )


# ============================================
# DASHBOARD
# ============================================

class DashboardLinesStatusView(APIView):
    """
    GET /api/dashboard/lines-status/
    Retourne le statut de toutes les lignes de production avec métriques temps réel
    
    Accès:
    - MANAGER: Toutes les lignes
    - SUPERVISEUR: Uniquement sa ligne assignée
    - OPERATEUR: Interdit
    """
    
    def get(self, request):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Invalid token"}, status=status.HTTP_401_UNAUTHORIZED)
        
        if user.role == 'OPERATEUR':
            return Response({"error": "Operators cannot access dashboard"}, status=status.HTTP_403_FORBIDDEN)
        
        # Filter lines based on role
        if user.role == 'MANAGER':
            lines = LigneProduction.objects.all()
        else:  # SUPERVISEUR
            if not user.ligne_affectation:
                return Response({"error": "No assigned line"}, status=status.HTTP_400_BAD_REQUEST)
            lines = LigneProduction.objects.filter(id=user.ligne_affectation.id)
        
        lines_data = []
        today = timezone.now().date()
        
        for ligne in lines:
            # Calculate metrics with TIME-AWARE OEE
            metrics = calculate_oee_metrics(ligne, today)
            
            # Check for active alerts (excluding PAUSE for alert display)
            active_alert = Alerte.objects.filter(
                ligne=ligne,
                statut__in=['NOUVELLE', 'EN_COURS']
            ).exclude(type_alerte='PAUSE').order_by('timestamp_debut').first()
            
            pause_alert = Alerte.objects.filter(
                ligne=ligne,
                type_alerte='PAUSE',
                statut='EN_COURS'
            ).first()
            
            # Determine status color
            if pause_alert:
                status_color = "gray"  # GRIS pour pause
                alert_active = True
                alert_type = "PAUSE"
                alert_time = format_elapsed_time_mmss(pause_alert.timestamp_debut)
            elif active_alert:
                status_color = "red"
                alert_active = True
                alert_type = active_alert.type_alerte
                alert_time = format_elapsed_time_mmss(active_alert.timestamp_debut)
            else:
                alert_active = False
                alert_time = None
                alert_type = None
                
                # Color based on OEE thresholds
                oee_value = float(metrics['oee'])
                if oee_value >= float(ligne.oee_seuil_orange):
                    status_color = "green"
                elif oee_value >= float(ligne.oee_seuil_rouge):
                    status_color = "orange"
                else:
                    status_color = "red"
            
            line_data = {
                "id": ligne.id,
                "name": ligne.nom,
                "status": status_color,
                "oee": round(float(metrics['oee']), 0),
                "pieces": metrics['total_ok'],
                "defects": metrics['total_nok'],
                "alert": alert_active,
                "alert_time": alert_time,
                "alert_type": alert_type,
                "objectif": ligne.objectif_journalier,
                "progression": round(metrics['progression_journaliere'], 1)
            }
            
            lines_data.append(line_data)
        
        # Calculate summary counts
        summary = {
            "green_count": len([l for l in lines_data if l["status"] == "green"]),
            "orange_count": len([l for l in lines_data if l["status"] == "orange"]),
            "red_count": len([l for l in lines_data if l["status"] == "red"]),
            "gray_count": len([l for l in lines_data if l["status"] == "gray"])
        }
        
        return Response(
            {
                "lines": lines_data,
                "summary": summary,
                "timestamp": timezone.now().isoformat()
            },
            status=status.HTTP_200_OK
        )
# ============================================
# SUPERVISOR - ALERTS MANAGEMENT
# À ajouter dans views.py
# ============================================

class SupervisorAlertsView(APIView):
    """
    GET /api/supervisor/alerts/
    Retourne les alertes actives et résolues du jour pour la ligne du superviseur
    """
    
    def get(self, request):
        # Authentication
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Non authentifié"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Token invalide"}, status=status.HTTP_401_UNAUTHORIZED)
        
        if user.role != 'SUPERVISEUR':
            return Response(
                {"error": "Seuls les superviseurs peuvent accéder aux alertes"},
                status=status.HTTP_403_FORBIDDEN
            )
        
        if not user.ligne_affectation:
            return Response(
                {"error": "Pas de ligne assignée"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        ligne = user.ligne_affectation
        today = timezone.now().date()
        
        # Get today's alerts for this line (exclude PAUSE alerts)
        alerts_queryset = Alerte.objects.filter(
            ligne=ligne,
            timestamp_debut__date=today
        ).exclude(type_alerte='PAUSE').order_by('-timestamp_debut')
        
        # Separate active and resolved
        active_alerts = []
        resolved_alerts = []
        
        for alert in alerts_queryset:
            alert_data = {
                "id": alert.id,
                "type_alerte": alert.type_alerte,
                "description": alert.description,
                "statut": alert.statut,
                "operateur_nom": alert.operateur.nom,
                "timestamp_debut": alert.timestamp_debut.isoformat(),
                "temps_ecoule": format_elapsed_time_mmss(alert.timestamp_debut) if alert.statut != 'RESOLUE' else None,
            }
            
            # Add timing info for resolved alerts
            if alert.statut == 'RESOLUE':
                if alert.timestamp_prise_en_charge and alert.timestamp_fin:
                    # Calculate TMR (Time to Response)
                    tmr = alert.timestamp_prise_en_charge - alert.timestamp_debut
                    tmr_seconds = int(tmr.total_seconds())
                    tmr_minutes = tmr_seconds // 60
                    tmr_secs = tmr_seconds % 60
                    
                    # Calculate TMDR (Time to Resolution)
                    tmdr = alert.timestamp_fin - alert.timestamp_prise_en_charge
                    tmdr_seconds = int(tmdr.total_seconds())
                    tmdr_minutes = tmdr_seconds // 60
                    tmdr_secs = tmdr_seconds % 60
                    
                    # Total duration
                    total_duration = alert.timestamp_fin - alert.timestamp_debut
                    total_seconds = int(total_duration.total_seconds())
                    total_minutes = total_seconds // 60
                    total_secs = total_seconds % 60
                    
                    alert_data.update({
                        "tmr": f"{tmr_minutes:02d}:{tmr_secs:02d}",
                        "tmdr": f"{tmdr_minutes:02d}:{tmdr_secs:02d}",
                        "duree_totale": f"{total_minutes:02d}:{total_secs:02d}",
                        "timestamp_prise_en_charge": alert.timestamp_prise_en_charge.isoformat(),
                        "timestamp_fin": alert.timestamp_fin.isoformat(),
                        "superviseur_nom": alert.superviseur.nom if alert.superviseur else None
                    })
                
                resolved_alerts.append(alert_data)
            else:
                active_alerts.append(alert_data)
        
        # Calculate stats
        total_today = len(alerts_queryset)
        en_cours_count = len([a for a in alerts_queryset if a.statut in ['NOUVELLE', 'EN_COURS']])
        resolues_count = len([a for a in alerts_queryset if a.statut == 'RESOLUE'])
        
        # Calculate average TMR for resolved alerts
        resolved_with_tmr = [a for a in alerts_queryset if a.statut == 'RESOLUE' and a.timestamp_prise_en_charge]
        if resolved_with_tmr:
            total_tmr_seconds = sum([
                (a.timestamp_prise_en_charge - a.timestamp_debut).total_seconds()
                for a in resolved_with_tmr
            ])
            avg_tmr_seconds = int(total_tmr_seconds / len(resolved_with_tmr))
            avg_tmr_minutes = avg_tmr_seconds // 60
            avg_tmr_secs = avg_tmr_seconds % 60
            tmr_moyen = f"{avg_tmr_minutes:02d}:{avg_tmr_secs:02d}"
        else:
            tmr_moyen = "00:00"
        
        return Response(
            {
                "ligne": ligne.nom,
                "date": today.isoformat(),
                "active_alerts": active_alerts,
                "resolved_alerts": resolved_alerts,
                "stats": {
                    "total_today": total_today,
                    "en_cours": en_cours_count,
                    "resolues": resolues_count,
                    "tmr_moyen": tmr_moyen
                }
            },
            status=status.HTTP_200_OK
        )


class TakeAlertView(APIView):
    """
    POST /api/supervisor/alerts/{id}/take/
    Prendre en charge une alerte (NOUVELLE → EN_COURS)
    """
    
    def post(self, request, alert_id):
        # Authentication
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Non authentifié"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Token invalide"}, status=status.HTTP_401_UNAUTHORIZED)
        
        if user.role != 'SUPERVISEUR':
            return Response(
                {"error": "Seuls les superviseurs peuvent prendre en charge des alertes"},
                status=status.HTTP_403_FORBIDDEN
            )
        
        if not user.ligne_affectation:
            return Response(
                {"error": "Pas de ligne assignée"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Get the alert
        try:
            alert = Alerte.objects.get(id=alert_id, ligne=user.ligne_affectation)
        except Alerte.DoesNotExist:
            return Response(
                {"error": "Alerte introuvable ou accès refusé"},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Check if alert is already taken or resolved
        if alert.statut != 'NOUVELLE':
            return Response(
                {"error": f"Alerte déjà {alert.statut.lower()}"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Take the alert
        alert.statut = 'EN_COURS'
        alert.timestamp_prise_en_charge = timezone.now()
        alert.superviseur = user
        alert.save()
        
        # Calculate TMR
        tmr = alert.timestamp_prise_en_charge - alert.timestamp_debut
        tmr_seconds = int(tmr.total_seconds())
        tmr_minutes = tmr_seconds // 60
        tmr_secs = tmr_seconds % 60
        tmr_formatted = f"{tmr_minutes:02d}:{tmr_secs:02d}"
        
        print(f"✅ Alerte prise en charge: ID {alert.id} | Type: {alert.type_alerte} | TMR: {tmr_formatted}")
        
        return Response(
            {
                "message": "Alerte prise en charge avec succès",
                "alert": AlerteSerializer(alert).data,
                "tmr": tmr_formatted
            },
            status=status.HTTP_200_OK
        )


class ResolveAlertView(APIView):
    """
    POST /api/supervisor/alerts/{id}/resolve/
    Marquer une alerte comme résolue (EN_COURS → RESOLUE)
    """
    
    def post(self, request, alert_id):
        # Authentication
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Non authentifié"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Token invalide"}, status=status.HTTP_401_UNAUTHORIZED)
        
        if user.role != 'SUPERVISEUR':
            return Response(
                {"error": "Seuls les superviseurs peuvent résoudre des alertes"},
                status=status.HTTP_403_FORBIDDEN
            )
        
        if not user.ligne_affectation:
            return Response(
                {"error": "Pas de ligne assignée"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Get the alert
        try:
            alert = Alerte.objects.get(id=alert_id, ligne=user.ligne_affectation)
        except Alerte.DoesNotExist:
            return Response(
                {"error": "Alerte introuvable ou accès refusé"},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Check if alert is in progress
        if alert.statut != 'EN_COURS':
            return Response(
                {"error": f"L'alerte doit être en cours pour être résolue (statut actuel: {alert.statut})"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Resolve the alert
        alert.statut = 'RESOLUE'
        alert.timestamp_fin = timezone.now()
        if not alert.superviseur:
            alert.superviseur = user
        alert.save()
        
        # Calculate TMDR
        if alert.timestamp_prise_en_charge:
            tmdr = alert.timestamp_fin - alert.timestamp_prise_en_charge
            tmdr_seconds = int(tmdr.total_seconds())
            tmdr_minutes = tmdr_seconds // 60
            tmdr_secs = tmdr_seconds % 60
            tmdr_formatted = f"{tmdr_minutes:02d}:{tmdr_secs:02d}"
        else:
            tmdr_formatted = "N/A"
        
        # Recalculate OEE after resolving alert
        metrics = calculate_oee_metrics(user.ligne_affectation)
        statut, _ = StatutLigne.objects.get_or_create(ligne=user.ligne_affectation)
        statut.etat = metrics['etat']
        statut.oee_actuel = metrics['oee']
        statut.disponibilite = metrics['disponibilite']
        statut.performance = metrics['performance']
        statut.qualite = metrics['qualite']
        statut.alerte_active = metrics['alerte_active']
        statut.save()
        
        print(f"✅ Alerte résolue: ID {alert.id} | Type: {alert.type_alerte} | TMDR: {tmdr_formatted}")
        
        return Response(
            {
                "message": "Alerte résolue avec succès",
                "alert": AlerteSerializer(alert).data,
                "tmdr": tmdr_formatted,
                "nouveau_statut_ligne": metrics['etat']
            },
            status=status.HTTP_200_OK
        )
    # ============================================
# STATISTICS ENDPOINTS
# À AJOUTER dans views.py
# ============================================

from django.db.models import Avg, Count, Sum, F, Q
from datetime import date, timedelta

class StatisticsOverviewView(APIView):
    """
    GET /api/statistics/overview/
    Vue d'ensemble des statistiques (OEE, TMR, Qualité)
    
    Query params:
    - ligne_id: ID de la ligne (optionnel, si vide = toutes)
    - period: 7 | 30 | 90 (jours)
    """
    
    def get(self, request):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Invalid token"}, status=status.HTTP_401_UNAUTHORIZED)
        
        # Get parameters
        ligne_id = request.GET.get('ligne_id')
        period_days = int(request.GET.get('period', 30))
        
        # Filter lines based on role and parameters
        if user.role == 'MANAGER':
            if ligne_id:
                lignes = LigneProduction.objects.filter(id=ligne_id)
            else:
                lignes = LigneProduction.objects.all()
        elif user.role == 'SUPERVISEUR':
            if not user.ligne_affectation:
                return Response({"error": "No assigned line"}, status=status.HTTP_400_BAD_REQUEST)
            lignes = LigneProduction.objects.filter(id=user.ligne_affectation.id)
        else:
            return Response({"error": "Access forbidden"}, status=status.HTTP_403_FORBIDDEN)
        
        # Date range
        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=period_days - 1)
        
        # Calculate metrics
        total_production = CompteurProduction.objects.filter(
            ligne__in=lignes,
            date_periode__gte=start_date,
            date_periode__lte=end_date
        ).aggregate(
            total_ok=Sum('pieces_ok'),
            total_nok=Sum('pieces_nok')
        )
        
        pieces_ok = total_production['total_ok'] or 0
        pieces_nok = total_production['total_nok'] or 0
        total_pieces = pieces_ok + pieces_nok
        
        # Quality rate
        quality_rate = (pieces_ok / total_pieces * 100) if total_pieces > 0 else 0
        
        # Average OEE
        statuts = StatutLigne.objects.filter(ligne__in=lignes)
        avg_oee = statuts.aggregate(Avg('oee_actuel'))['oee_actuel__avg'] or 0
        avg_disponibilite = statuts.aggregate(Avg('disponibilite'))['disponibilite__avg'] or 0
        avg_performance = statuts.aggregate(Avg('performance'))['performance__avg'] or 0
        
        # TMR calculation
        resolved_alerts = Alerte.objects.filter(
            ligne__in=lignes,
            statut='RESOLUE',
            timestamp_debut__date__gte=start_date,
            timestamp_debut__date__lte=end_date,
            timestamp_prise_en_charge__isnull=False
        ).exclude(type_alerte='PAUSE')
        
        tmr_list = []
        for alert in resolved_alerts:
            tmr_seconds = (alert.timestamp_prise_en_charge - alert.timestamp_debut).total_seconds()
            tmr_list.append(tmr_seconds / 60)  # Convert to minutes
        
        avg_tmr = sum(tmr_list) / len(tmr_list) if tmr_list else 0
        
        return Response({
            "period": {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "days": period_days
            },
            "oee": {
                "current": round(float(avg_oee), 1),
                "disponibilite": round(float(avg_disponibilite), 1),
                "performance": round(float(avg_performance), 1),
                "qualite": round(quality_rate, 1)
            },
            "tmr": {
                "average_minutes": round(avg_tmr, 1),
                "total_alerts": len(tmr_list)
            },
            "quality": {
                "rate": round(quality_rate, 1),
                "pieces_ok": pieces_ok,
                "pieces_nok": pieces_nok,
                "total": total_pieces
            }
        }, status=status.HTTP_200_OK)


class StatisticsOEETrendView(APIView):
    """
    GET /api/statistics/oee-trend/
    Évolution de l'OEE jour par jour
    
    Query params:
    - ligne_id: ID de la ligne
    - period: 7 | 30 | 90
    """
    
    def get(self, request):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Invalid token"}, status=status.HTTP_401_UNAUTHORIZED)
        
        ligne_id = request.GET.get('ligne_id')
        period_days = int(request.GET.get('period', 30))
        
        # Get ligne
        if user.role == 'MANAGER':
            if not ligne_id:
                return Response({"error": "ligne_id required"}, status=status.HTTP_400_BAD_REQUEST)
            try:
                ligne = LigneProduction.objects.get(id=ligne_id)
            except LigneProduction.DoesNotExist:
                return Response({"error": "Line not found"}, status=status.HTTP_404_NOT_FOUND)
        elif user.role == 'SUPERVISEUR':
            if not user.ligne_affectation:
                return Response({"error": "No assigned line"}, status=status.HTTP_400_BAD_REQUEST)
            ligne = user.ligne_affectation
        else:
            return Response({"error": "Access forbidden"}, status=status.HTTP_403_FORBIDDEN)
        
        # Date range
        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=period_days - 1)
        
        # Get daily production
        daily_data = []
        current_date = start_date
        
        while current_date <= end_date:
            production = CompteurProduction.objects.filter(
                ligne=ligne,
                date_periode=current_date
            ).aggregate(
                total_ok=Sum('pieces_ok'),
                total_nok=Sum('pieces_nok')
            )
            
            pieces_ok = production['total_ok'] or 0
            pieces_nok = production['total_nok'] or 0
            total_pieces = pieces_ok + pieces_nok
            
            # Calculate OEE for this day (simplified)
            if total_pieces > 0:
                qualite = (pieces_ok / total_pieces * 100)
                performance = min((total_pieces / ligne.objectif_journalier * 100), 100)
                disponibilite = 100  # Simplified
                oee = (disponibilite * performance * qualite) / 10000
            else:
                oee = 0
                qualite = 0
                performance = 0
                disponibilite = 0
            
            daily_data.append({
                "date": current_date.isoformat(),
                "oee": round(oee, 1),
                "qualite": round(qualite, 1),
                "performance": round(performance, 1),
                "disponibilite": round(disponibilite, 1),
                "pieces": total_pieces
            })
            
            current_date += timedelta(days=1)
        
        return Response({
            "ligne": ligne.nom,
            "period": period_days,
            "data": daily_data
        }, status=status.HTTP_200_OK)


class StatisticsParetoView(APIView):
    """
    GET /api/statistics/pareto/
    Analyse Pareto des types d'alertes
    
    Query params:
    - ligne_id: ID de la ligne (optionnel)
    - period: 7 | 30 | 90
    """
    
    def get(self, request):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Invalid token"}, status=status.HTTP_401_UNAUTHORIZED)
        
        ligne_id = request.GET.get('ligne_id')
        period_days = int(request.GET.get('period', 30))
        
        # Filter lines
        if user.role == 'MANAGER':
            if ligne_id:
                lignes = LigneProduction.objects.filter(id=ligne_id)
            else:
                lignes = LigneProduction.objects.all()
        elif user.role == 'SUPERVISEUR':
            if not user.ligne_affectation:
                return Response({"error": "No assigned line"}, status=status.HTTP_400_BAD_REQUEST)
            lignes = LigneProduction.objects.filter(id=user.ligne_affectation.id)
        else:
            return Response({"error": "Access forbidden"}, status=status.HTTP_403_FORBIDDEN)
        
        # Date range
        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=period_days - 1)
        
        # Count alerts by type (exclude PAUSE)
        alert_counts = Alerte.objects.filter(
            ligne__in=lignes,
            timestamp_debut__date__gte=start_date,
            timestamp_debut__date__lte=end_date
        ).exclude(type_alerte='PAUSE').values('type_alerte').annotate(
            count=Count('id')
        ).order_by('-count')
        
        total_alerts = sum([item['count'] for item in alert_counts])
        
        # Build Pareto data
        pareto_data = []
        cumulative = 0
        
        for item in alert_counts:
            percentage = (item['count'] / total_alerts * 100) if total_alerts > 0 else 0
            cumulative += percentage
            
            pareto_data.append({
                "type": item['type_alerte'],
                "count": item['count'],
                "percentage": round(percentage, 1),
                "cumulative": round(cumulative, 1)
            })
        
        return Response({
            "period": period_days,
            "total_alerts": total_alerts,
            "pareto": pareto_data
        }, status=status.HTTP_200_OK)


class StatisticsTMRTrendView(APIView):
    """
    GET /api/statistics/tmr-trend/
    Évolution du TMR jour par jour
    
    Query params:
    - ligne_id: ID de la ligne (optionnel)
    - period: 7 | 30 | 90
    """
    
    def get(self, request):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token or not token.startswith('proto_token_'):
            return Response({"error": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED)
        
        try:
            user_id = int(token.replace('proto_token_', ''))
            user = Utilisateur.objects.get(id=user_id)
        except (ValueError, Utilisateur.DoesNotExist):
            return Response({"error": "Invalid token"}, status=status.HTTP_401_UNAUTHORIZED)
        
        ligne_id = request.GET.get('ligne_id')
        period_days = int(request.GET.get('period', 30))
        
        # Filter lines
        if user.role == 'MANAGER':
            if ligne_id:
                lignes = LigneProduction.objects.filter(id=ligne_id)
            else:
                lignes = LigneProduction.objects.all()
        elif user.role == 'SUPERVISEUR':
            if not user.ligne_affectation:
                return Response({"error": "No assigned line"}, status=status.HTTP_400_BAD_REQUEST)
            lignes = LigneProduction.objects.filter(id=user.ligne_affectation.id)
        else:
            return Response({"error": "Access forbidden"}, status=status.HTTP_403_FORBIDDEN)
        
        # Date range
        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=period_days - 1)
        
        # Get daily TMR
        daily_tmr = []
        current_date = start_date
        
        while current_date <= end_date:
            alerts = Alerte.objects.filter(
                ligne__in=lignes,
                timestamp_debut__date=current_date,
                statut='RESOLUE',
                timestamp_prise_en_charge__isnull=False
            ).exclude(type_alerte='PAUSE')
            
            if alerts.exists():
                tmr_values = []
                for alert in alerts:
                    tmr_seconds = (alert.timestamp_prise_en_charge - alert.timestamp_debut).total_seconds()
                    tmr_values.append(tmr_seconds / 60)
                
                avg_tmr = sum(tmr_values) / len(tmr_values)
                alert_count = len(tmr_values)
            else:
                avg_tmr = 0
                alert_count = 0
            
            daily_tmr.append({
                "date": current_date.isoformat(),
                "tmr": round(avg_tmr, 1),
                "alert_count": alert_count
            })
            
            current_date += timedelta(days=1)
        
        return Response({
            "period": period_days,
            "data": daily_tmr
        }, status=status.HTTP_200_OK)