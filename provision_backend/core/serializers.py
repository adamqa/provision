from rest_framework import serializers
from .models import Alerte, LigneProduction, Utilisateur, StatutLigne, CompteurProduction

class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField()

class LigneProductionSerializer(serializers.ModelSerializer):
    class Meta:
        model = LigneProduction
        fields = '__all__'

class UserSerializer(serializers.ModelSerializer):
    ligne_affectation = LigneProductionSerializer(read_only=True)  # ✨ Retourne l'objet complet
    
    class Meta:
        model = Utilisateur
        fields = ['id', 'nom', 'email', 'role', 'ligne_affectation']

class StatutLigneSerializer(serializers.ModelSerializer):
    ligne = LigneProductionSerializer(read_only=True)
    
    class Meta:
        model = StatutLigne
        fields = '__all__'

class AlerteSerializer(serializers.ModelSerializer):
    operateur_nom = serializers.CharField(source='operateur.nom', read_only=True)
    ligne_nom = serializers.CharField(source='ligne.nom', read_only=True)
    temps_ecoule = serializers.SerializerMethodField()
    
    class Meta:
        model = Alerte
        fields = [
            'id', 'ligne', 'ligne_nom', 'type_alerte', 'description',
            'statut', 'timestamp_debut', 'timestamp_prise_en_charge',
            'timestamp_fin', 'operateur', 'operateur_nom', 'superviseur',
            'temps_ecoule'
        ]
        read_only_fields = ['timestamp_debut', 'operateur']
    
    def get_temps_ecoule(self, obj):
        """Calculate elapsed time in MM:SS format"""
        from django.utils import timezone
        if obj.statut == 'RESOLUE':
            return None
        elapsed = timezone.now() - obj.timestamp_debut
        total_seconds = int(elapsed.total_seconds())
        minutes = total_seconds // 60
        seconds = total_seconds % 60
        return f"{minutes:02d}:{seconds:02d}"

class CreateAlerteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Alerte
        fields = ['type_alerte', 'description']
    
    def validate_type_alerte(self, value):
        valid_types = ['QUALITE', 'MACHINE', 'MATERIEL', 'PAUSE', 'AUTRE']  # ✨ PAUSE ajouté
        if value not in valid_types:
            raise serializers.ValidationError(f"Type must be one of: {', '.join(valid_types)}")
        return value

class CountingInputSerializer(serializers.Serializer):
    """Input validation for counting submission"""
    pieces_ok = serializers.IntegerField(min_value=0)
    pieces_nok = serializers.IntegerField(min_value=0)
    
    def validate(self, data):
        """Ensure at least one piece is counted"""
        if data['pieces_ok'] == 0 and data['pieces_nok'] == 0:
            raise serializers.ValidationError("Au moins une pièce doit être saisie")
        return data

class CompteurProductionSerializer(serializers.ModelSerializer):
    """Serializer for production counter entries"""
    superviseur_nom = serializers.CharField(source='superviseur.nom', read_only=True)
    ligne_nom = serializers.CharField(source='ligne.nom', read_only=True)
    
    class Meta:
        model = CompteurProduction
        fields = [
            'id', 'ligne', 'ligne_nom', 'timestamp_saisie', 
            'pieces_ok', 'pieces_nok', 'superviseur', 'superviseur_nom', 
            'date_periode'
        ]
        read_only_fields = ['timestamp_saisie', 'superviseur', 'date_periode']