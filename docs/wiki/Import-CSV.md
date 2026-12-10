# Import CSV

**Objectif :** remplir un compte à partir du fichier exporté par votre banque, sans ressaisie.

## Préparer le fichier

1. Exportez le CSV **tel quel** depuis votre banque (web ou app).  
2. **Évitez** de réenregistrer le fichier avec Excel : l’encodage et le séparateur peuvent casser.  
3. Un fichier = **un compte** HA Finances.

## Importer

1. *Paramètres* › *Import / Export* › **Importer un CSV**  
   (ou via l’assistant de création de compte, étape CSV).  
2. Choisissez le **compte cible**.  
3. Sélectionnez le fichier. Séparateur, décimale et format de date sont **redétectés** à chaque nouveau fichier — vérifiez-les.  
4. Associez les colonnes : date, libellé, montant **signé** **ou** débit / crédit.  
5. **Aperçu** : contrôlez le statut de chaque ligne.  
6. Cochez les lignes à importer, puis **Importer**.

## Doublons

L’aperçu signale :

- doublons **dans le fichier** ;
- doublons **déjà en base** (même date + montant + libellé).

Par défaut les doublons sont décochés. Vous pouvez les forcer si besoin (réimport volontaire).

## Virements (« Vir »)

Les libellés contenant « Vir » sont souvent proposés comme **virements**.  
Sans compte contrepartie reconnu :

- la ligne part en **dépense** ou **recette** (selon le sens) ;
- un compte « virement par défaut » optionnel sert si le libellé mentionne un autre de vos comptes.

## Après l’import

- Relancez l’assistant (ou *Paramètres*) pour transformer les **récurrences** en paiements planifiés et **catégoriser** les libellés répétés.  
- Ou catégorisez à la main / en sélection multiple sur la fiche du compte.

## Export CSV

*Paramètres* › **Exporter CSV** : format natif des opérations (virements exclus). Utile pour une copie plate, pas comme sauvegarde complète (préférez le JSON — voir [Sécurité et sauvegarde](Securite-et-sauvegarde)).

## Pièges fréquents

- Changer de banque / de fichier sans vérifier le mapping → mauvais montants ou dates.  
- Importer deux fois le même relevé sans regarder les doublons.  
- Attendre un sync bancaire automatique : **pas d’OFX / open banking** dans cette version.

---

**Navigation**

← [Précédent : Premiers pas](Premiers-pas) · [Suivant : Paiements planifiés](Paiements-planifies) →

