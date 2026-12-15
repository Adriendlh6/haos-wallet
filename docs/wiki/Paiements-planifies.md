# Paiements planifiés

**Objectif :** suivre loyers, salaires et abonnements sans créer les écritures tout seuls — **vous validez** chaque échéance.

## Créer un paiement

1. *Paramètres* › **Paiements planifiés** › nouveau.  
2. Type : dépense, recette ou virement.  
3. Compte(s), montant, catégorie / étiquettes.  
4. Fréquence : une fois, jour, semaine, mois, trimestre, année (avec un pas, ex. toutes les 2 semaines).  
5. Première échéance, éventuellement date de fin ou nombre d’occurrences.

Astuce : après un **import CSV**, l’assistant de compte peut **proposer** des récurrences détectées (3+ occurrences sur 2 mois).

## Valider une échéance

Rien n’est créé automatiquement.

1. Sur l’**Accueil** (bloc Activité / À venir) ou dans la liste / calendrier des planifiés.  
2. **Valider** : crée la transaction (montant et date modifiables juste avant).  
3. **Passer** : ignore cette occurrence.  
4. Les échéances dépassées apparaissent **En retard** ; validez dans l’ordre.

## Détail et historique

Un **clic** sur un paiement planifié (liste) ouvre une fiche de détail : infos, historique des échéances passées, graphique des montants et total confirmé.

Dans le tableau d’historique (menu **⋮** en fin de ligne) :

| Statut | Actions |
| --- | --- |
| **Ignorée** | **Confirmer** (crée l’opération manquante) · **Reprogrammer** (annule le *Passer* et remet l’échéance comme prochaine, sans créer d’écriture) |
| **Confirmée** | **Modifier l’opération** (ouvre l’écriture liée — utile en cas de mauvais rapprochement) |

Les colonnes distinguent la date d’**échéance** prévue et la date réelle de l’**opération**.

## Sur la fiche compte

Sur un compte, le bouton calendrier (**Paiements planifiés**) liste les récurrences liées à ce compte (source ou destination d’un virement) dans une fenêtre dédiée.

## Calendrier et prévision

- Vue **Liste** ou **Calendrier** avec navigation mois par mois.  
- **Prévision de solde** (30 / 60 / 90 jours) : solde actuel + échéances à venir (les retards comptent « aujourd’hui »).  
- Sur la fiche d’un compte : **Prévisionnel** sur ~6 mois (échéances + restes de budgets cohérents).

## Pause et modifications

- **En pause** : suspend sans supprimer.  
- Supprimer un planifié **conserve** les transactions déjà validées.  
- Changer la première date ou la fréquence **repart de zéro** pour les prochaines occurrences.

## Pièges fréquents

- Attendre que le loyer apparaisse tout seul dans le compte : il faut **Valider**.  
- Compter un virement planifié comme une dépense dans le budget du mois (les virements sont exclus des totaux dépense/recette).  
- Oublier de lier un planifié à une **dette** / carte quand le remboursement doit réduire l’encours (voir [Comptes avancés](Comptes-avances)).  
- Avoir *Passé* une échéance future par erreur : utilisez **Reprogrammer** dans le détail, pas **Confirmer** (sinon une écriture est créée).

---

**Navigation**

← [Précédent : Import CSV](Import-CSV) · [Suivant : Budgets](Budgets) →

