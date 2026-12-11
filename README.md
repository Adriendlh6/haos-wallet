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

[![Ajouter le dépôt dans Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FAdriendlh6%2Fhaos-wallet)

### 1. Ajouter le dépôt personnalisé

Le plus simple : cliquez sur le badge ci-dessus (ouvre Home Assistant avec l’URL déjà remplie), puis validez **Ajouter**.

Sinon, à la main :

1. Ouvrez **Paramètres → Modules complémentaires → Boutique des modules complémentaires**.
2. Menu (⋮) en haut à droite → **Dépôts**.
3. Collez l’URL : `https://github.com/Adriendlh6/haos-wallet`
4. Cliquez sur **Ajouter**.

### 2. Installer l’add-on

1. Dans la boutique, ouvrez **HA Finances**.
2. Cliquez sur **Installer**, puis **Démarrer**.
3. Cochez éventuellement **Afficher dans la barre latérale**.
4. Ouvrez **HA Finances** depuis le menu HA.

Accès habituel : panneau latéral / ingress HA.

Accès direct optionnel :

- HTTP : fiche add-on → **Réseau** → mapper `8099/tcp` → `http://<IP-HA>:8099`
- HTTPS (domaine) : certificats HA dans `/ssl`, option `ssl` activée, mapper `8150/tcp` → `https://votredomaine:8150` (évite 8443, souvent déjà l’UI HA ; 8099 reste HTTP pour l’ingress)

Cet accès direct contourne l’auth HA ; activez le verrouillage. Détails : [`wallet/DOCS.md`](wallet/DOCS.md).

Les données (comptes / transactions) sont conservées dans le volume de l’add-on (`/data`).

## Documentation

- **Tutoriels** (wiki) : [github.com/Adriendlh6/haos-wallet/wiki](https://github.com/Adriendlh6/haos-wallet/wiki)  
- Référence détaillée : [`wallet/DOCS.md`](wallet/DOCS.md)  
- Dans l’app : *Paramètres* › *Communauté* › **Tutoriels (wiki)**

## Feuille de route

Livré : comptes, transactions, virements, catégories, étiquettes, filtres, tableau de bord, budgets, statistiques, paiements planifiés, modèles, multi-utilisateur optionnel, objectifs et dettes, import/export JSON complet de l’espace courant, import/export CSV des opérations. 

À venir : multi-devises, capteurs Home Assistant, suivi crypto,...

## Licence

Usage personnel
