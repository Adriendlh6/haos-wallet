# HA Finances

Add-on Home Assistant OS pour gérer ses finances personnelles : **comptes**, **transactions**, **virements**, **catégories**, **étiquettes**, **budgets**, recherche et filtres, tableau de bord mensuel, verrouillage optionnel par mot de passe, **multi-utilisateur** optionnel (1 utilisateur HA = 1 espace). Interface en français. Données persistées en SQLite dans le volume de l’add-on. Aucune entité Home Assistant dans cette version.


## Architecture

| Élément | Choix |
| --- | --- |
| Runtime | Python 3 (Alpine base HA) |
| API / UI | FastAPI + page web légère (`www/`) |
| Persistance | SQLite dans `/data/wallet.db` |
| Accès HA | Ingress (panneau latéral « HA Finances ») |

Structure du dépôt :

```text
repository.yaml          # Métadonnées du dépôt d’add-ons
wallet/
  config.yaml            # Définition de l’add-on
  icon.png / logo.png    # Icône boutique HAOS + logo fiche add-on
  Dockerfile
  build.yaml
  run.sh
  app/                   # API FastAPI
  www/                   # Interface française
```

## Installation sur Home Assistant OS

Préférez le dépôt **GitHub** public (HAOS charge les add-ons depuis une URL Git HTTPS) :

`https://github.com/Adriendlh6/haos-wallet`

### 1. Ajouter le dépôt personnalisé

1. Ouvrez **Paramètres → Modules complémentaires → Boutique des modules complémentaires**.
2. Menu (⋮) en haut à droite → **Dépôts**.
3. Collez l’URL : `https://github.com/Adriendlh6/haos-wallet`
4. Cliquez sur **Ajouter**.

### 2. Installer l’add-on

1. Dans la boutique, ouvrez **HA Finances**.
2. Cliquez sur **Installer**, puis **Démarrer**.
3. Cochez éventuellement **Afficher dans la barre latérale**.
4. Ouvrez **HA Finances** depuis le menu HA.

Accès habituel : panneau latéral / ingress HA. Pour un accès direct optionnel (`http://<IP-HA>:8099`), ouvrez la fiche de l’add-on → **Réseau** et mappez le port `8099/tcp` (désactivé par défaut). Cet accès contourne l’auth HA ; avec le multi-utilisateur, préférez le panneau. Sur le LAN, activez le verrouillage par mot de passe.

Les données (comptes / transactions) sont conservées dans le volume de l’add-on (`/data`).

## Feuille de route

Livré : comptes, transactions, virements, catégories, étiquettes, filtres, tableau de bord, budgets, statistiques, paiements planifiés, modèles, multi-utilisateur optionnel, objectifs et dettes, import/export JSON complet de l’espace courant, import/export CSV des opérations. 

À venir : multi-devises, capteurs Home Assistant, suivi crypto,...

## Licence

Usage personnel
