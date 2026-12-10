# Premiers pas

**Objectif :** avoir un compte prêt et enregistrer votre première opération en quelques minutes.

## 1. Installer HA Finances

Suivez l’installation dans le [README](https://github.com/Adriendlh6/haos-wallet#installation-sur-home-assistant-os) : ajoutez le dépôt, installez l’add-on, démarrez-le, puis ouvrez-le depuis la barre latérale Home Assistant.

## 2. Créer un premier compte

1. Onglet **Comptes** → **Nouveau compte** (ou équivalent « + »).  
2. Choisissez un type **Compte courant**, **Épargne** ou **Autre** pour démarrer simplement.  
3. Indiquez au minimum le **nom** (et la banque si vous voulez regrouper vos comptes).  
4. Validez.

Après la création, un **assistant en 4 étapes** s’ouvre :

| Étape | À faire | Vous pouvez… |
| --- | --- | --- |
| 1 Création | Déjà faite | — |
| 2 CSV | Importer un relevé de cette banque | **Passer** |
| 3 Récurrences | Cocher les abonnements / prélèvements détectés → paiements planifiés | **Passer** |
| 4 Catégories | Assigner une catégorie aux libellés répétés | **Terminer** |

Les étapes 2 à 4 sont facultatives : vous pourrez importer ou catégoriser plus tard.

> Les cartes de crédit et prêts ont un formulaire dédié (plafond, mensualité…) et **n’ouvrent pas** cet assistant — voir [Comptes avancés](Comptes-avances).

## 3. Ajouter une première transaction

1. Bouton **+** (ou depuis la fiche du compte → **Ajouter une transaction**).  
2. Choisissez **Dépense** ou **Recette**.  
3. Compte, montant, date, libellé.  
4. Catégorie (et étiquettes si besoin).  
5. Enregistrez.

Astuce : en retapant un libellé déjà utilisé, la **catégorie** et les **étiquettes** de la dernière occurrence peuvent se préremplir.

## 4. Se repérer dans l’interface

- **Accueil** : résumé du mois, activité, budgets à surveiller.  
- **Comptes** : liste, soldes, patrimoine.  
- **Stats** : analyses sur une période.  
- **Budgets** / **Paramètres** : organisation, planifiés, import/export, sécurité.

## Pièges fréquents

- Un **virement** entre deux comptes n’est ni une dépense ni une recette dans les totaux du mois.  
- Le solde d’un compte = solde initial + toutes les écritures (virements inclus).  
- Sans catégorie, les budgets « toutes dépenses » comptent quand même l’opération ; les budgets ciblés non.

---

**Navigation**

← [Précédent : Accueil](Home) · [Suivant : Import CSV](Import-CSV) →

