from django.contrib import admin
from .models import Utilisateur, LigneProduction, Alerte, CompteurProduction, StatutLigne

@admin.register(Utilisateur)
class UtilisateurAdmin(admin.ModelAdmin):
    list_display = ['nom', 'email', 'role', 'ligne_affectation']
    list_filter = ['role']
    search_fields = ['nom', 'email']

@admin.register(LigneProduction)
class LigneProductionAdmin(admin.ModelAdmin):
    list_display = ['nom', 'objectif_journalier', 'cadence_theorique']

@admin.register(Alerte)
class AlerteAdmin(admin.ModelAdmin):
    list_display = ['ligne', 'type_alerte', 'statut', 'timestamp_debut']
    list_filter = ['type_alerte', 'statut']

@admin.register(CompteurProduction)
class CompteurProductionAdmin(admin.ModelAdmin):
    list_display = ['ligne', 'date_periode', 'pieces_ok', 'pieces_nok']

@admin.register(StatutLigne)
class StatutLigneAdmin(admin.ModelAdmin):
    list_display = ['ligne', 'etat', 'oee_actuel', 'alerte_active']