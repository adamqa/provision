from django.db import models

class RoleChoices(models.TextChoices):
    OPERATEUR = 'OPERATEUR', 'Opérateur'
    SUPERVISEUR = 'SUPERVISEUR', 'Superviseur'
    MANAGER = 'MANAGER', 'Manager'

class TypeAlerteChoices(models.TextChoices):
    QUALITE = 'QUALITE', 'Qualité'
    MACHINE = 'MACHINE', 'Machine'
    MATERIEL = 'MATERIEL', 'Matériel'
    PAUSE = 'PAUSE', 'Pause'  # ✨ NOUVEAU: Pour gérer les pauses
    AUTRE = 'AUTRE', 'Autre'

class StatutAlerteChoices(models.TextChoices):
    NOUVELLE = 'NOUVELLE', 'Nouvelle'
    EN_COURS = 'EN_COURS', 'En cours'  # Changed from 'EN COURS' to 'EN_COURS' (no space)
    RESOLUE = 'RESOLUE', 'Résolue'

class EtatLigneChoices(models.TextChoices):
    VERT = 'VERT', 'Vert'
    ORANGE = 'ORANGE', 'Orange'
    ROUGE = 'ROUGE', 'Rouge'
    GRIS = 'GRIS', 'Gris'  # ✨ NOUVEAU: Pour ligne en pause

class LigneProduction(models.Model):
    nom = models.CharField(max_length=100)
    objectif_journalier = models.IntegerField()
    oee_seuil_orange = models.DecimalField(max_digits=5, decimal_places=2)
    oee_seuil_rouge = models.DecimalField(max_digits=5, decimal_places=2)
    cadence_theorique = models.IntegerField()

    class Meta:
        db_table = 'LigneProduction'

    def __str__(self):
        return self.nom

class Utilisateur(models.Model):
    nom = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    password = models.CharField(max_length=255)  # Plain text for prototype
    role = models.CharField(max_length=20, choices=RoleChoices.choices)
    ligne_affectation = models.ForeignKey(LigneProduction, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        db_table = 'Utilisateur'

    def __str__(self):
        return f"{self.nom} ({self.role})"

class Alerte(models.Model):
    ligne = models.ForeignKey(LigneProduction, on_delete=models.CASCADE)
    type_alerte = models.CharField(max_length=20, choices=TypeAlerteChoices.choices)
    description = models.TextField(blank=True)
    statut = models.CharField(max_length=20, choices=StatutAlerteChoices.choices, default='NOUVELLE')
    timestamp_debut = models.DateTimeField(auto_now_add=True)
    timestamp_prise_en_charge = models.DateTimeField(null=True, blank=True)
    timestamp_fin = models.DateTimeField(null=True, blank=True)
    operateur = models.ForeignKey(Utilisateur, related_name='alertes_creees', on_delete=models.CASCADE)
    superviseur = models.ForeignKey(Utilisateur, null=True, blank=True, related_name='alertes_prises', on_delete=models.SET_NULL)

    class Meta:
        db_table = 'Alerte'

    def __str__(self):
        return f"{self.type_alerte} - {self.ligne.nom} ({self.statut})"

class CompteurProduction(models.Model):
    ligne = models.ForeignKey(LigneProduction, on_delete=models.CASCADE)
    timestamp_saisie = models.DateTimeField(auto_now_add=True)
    pieces_ok = models.PositiveIntegerField(default=0)
    pieces_nok = models.PositiveIntegerField(default=0)
    superviseur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE)
    date_periode = models.DateField()

    class Meta:
        db_table = 'CompteurProduction'
        unique_together = ['ligne', 'date_periode']

    def __str__(self):
        return f"{self.ligne.nom} - {self.date_periode} (OK: {self.pieces_ok}, NOK: {self.pieces_nok})"

class StatutLigne(models.Model):
    ligne = models.OneToOneField(LigneProduction, on_delete=models.CASCADE, primary_key=True)
    etat = models.CharField(max_length=20, choices=EtatLigneChoices.choices, default='VERT')
    oee_actuel = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    disponibilite = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    performance = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    qualite = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    alerte_active = models.BooleanField(default=False)
    last_update = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'StatutLigne'

    def __str__(self):
        return f"{self.ligne.nom} - {self.etat} (OEE: {self.oee_actuel}%)"