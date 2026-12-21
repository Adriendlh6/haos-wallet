# Comptes avancés

**Objectif :** bien choisir le type de compte et gérer cartes, prêts, clôture et options.

## Types de comptes

| Type | Usage typique |
| --- | --- |
| **Compte courant** | Quotidien ; assistant de création (CSV → récurrences → catégories). |
| **Épargne** | Cagnottes ; objectifs liés possibles. |
| **Crypto** | Portefeuille watch-only multi-adresses / multi-chaînes. |
| **Autre** | Tout le reste « simple » ; même assistant que courant / épargne. |
| **Carte de crédit** | Encours, plafond, modes renouvelable / différé. |
| **Prêt** | Emprunt avec échéancier / dette liée. |

Sur **Comptes**, le résumé distingue Liquidité, Épargne, Crédit (dus) et Patrimoine. Les comptes crypto comptent dans l’épargne / patrimoine via le solde fiat actualisé.

## Options utiles

- **Banque** (optionnelle) : regroupement et sous-total.  
- **Découvert** / **montant maximum** : indicatifs (jauge), ne bloquent pas les écritures.  
- **Hors analyse** : le compte reste utilisable mais est **ignoré** dans le solde total, les totaux du mois, les stats globales et les budgets (sauf si vous filtrez ce compte précis).  
- **Clôturer** : plus de nouvelles opérations ; historique consultable. **Réactiver** pour rouvrir.

## Carte de crédit

Le montant mis en avant est l’**encours** (ce que vous devez). Les achats sont des dépenses.

- **Crédit renouvelable** : plafond, compte de prélèvement, mensualité (TAEG / assurance optionnels) → **dette liée**. *Rembourser* (seul le capital réduit l’encours), *Planifier*, fin estimée si la mensualité est tenue.  
- **Débit différé** : jour de débit (1–28) ; *Planifier* crée un virement mensuel compte → carte ; à chaque *Valider*, le montant peut être prérempli avec l’encours.

## Prêt / emprunt

Saisissez capital, mensualité, assurance, durée, 1ʳᵉ échéance (et éventuelle 1ʳᵉ mensualité différente). Une **dette liée** et un échéancier en découlent. *Rembourser* / *Planifier* / *Rapprocher* : seul le **capital** réduit le reste dû.

Détail objectifs & dettes : *Paramètres* › *Objectifs et dettes*.

## Crypto (watch-only)

Compte de **suivi uniquement** : créez d’abord un **portefeuille**, puis ajoutez dedans une ou plusieurs **adresses publiques** (multi-chaînes). Aucune clé privée n’est demandée ni stockée.

- **Bitcoin** : BTC.  
- **Ethereum** : ETH + USDT, USDC, DAI, WETH.  
- **Solana** : SOL + tous les SPL avec prix CoinGecko (découverte auto).  
- **Base, Arbitrum, Optimism** : ETH + USDC, USDT.  
- **Polygon** : POL + USDC, USDT.  
- **BNB Chain** : BNB + USDC, USDT.  
- Une adresse `0x…` n’a **pas** le même solde selon la chaîne (Ethereum ≠ Base ≠ Arbitrum…).  
- Les stables **bridgés** EVM (USDC.e, USDbC) ne sont pas suivis.  
- Sur Solana, seuls les SPL **valorisés par CoinGecko** apparaissent (les mints sans prix sont omis).  
- Le solde du portefeuille est la **somme fiat** des adresses ; *Actualiser le solde* relit toutes les adresses.  
- Pas d’écritures locales ni de virements vers/depuis ce compte.  
- Les anciens comptes « 1 adresse = 1 compte » ne sont pas convertis automatiquement : recréez un portefeuille si besoin.  
- Les API publiques peuvent être rate-limitées.

## Pièges fréquents

- Mettre une carte en « courant » : pas d’encours / plafond dédiés.  
- Oublier *Hors analyse* sur une carte si vous ne voulez pas que l’encours tire le patrimoine affiché vers le bas.  
- Rembourser en « dépense » libre sans passer par *Rembourser* : l’encours / dette peut ne pas suivre correctement.

---

**Navigation**

← [Précédent : Budgets](Budgets) · [Suivant : Sécurité et sauvegarde](Securite-et-sauvegarde) →

