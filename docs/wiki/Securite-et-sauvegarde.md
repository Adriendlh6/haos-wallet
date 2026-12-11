# Sécurité et sauvegarde

**Objectif :** protéger l’accès à l’interface et pouvoir restaurer votre espace en cas de souci.

## Verrouillage par mot de passe

Désactivé par défaut.

1. *Paramètres* › **Sécurité** › **Verrouillage**.  
2. Choisissez un mot de passe (ou PIN, 4 caractères min.) et la durée d’inactivité (1 min à 1 h).  
3. L’écran de déverrouillage apparaît à l’ouverture et après inactivité (aussi au retour au premier plan, ex. iPhone).

Sans déverrouillage, le serveur **refuse** les requêtes de données.  
Le mot de passe est stocké en hash (jamais en clair). Après plusieurs erreurs, les tentatives sont temporairement bloquées.

### Mot de passe oublié

Dans la configuration de l’add-on Home Assistant : activez **reset_lock**, redémarrez. Le verrouillage est retiré, **les données restent**. Désactivez ensuite l’option.

### Limites

- Protège contre quelqu’un qui a déjà accès à Home Assistant / l’UI.  
- **Ne chiffre pas** le fichier SQLite `/data/wallet.db`.  
- Face ID côté app HA protège toute l’app compagnon, donc aussi HA Finances.

## Sauvegarde JSON (recommandée)

*Paramètres* › *Import / Export* :

- **Exporter JSON** : sauvegarde complète de l’espace (comptes, transactions, budgets, planifiés, modèles, objectifs/dettes…).  
- **Importer JSON** : **remplace** entièrement l’espace courant (confirmation demandée).

Faites une export avant une manip risquée ou une migration.

## Multi-utilisateur (résumé)

Option add-on **multi_user** : 1 utilisateur Home Assistant = 1 espace SQLite isolé.

- Activez dans la fiche add-on → Configuration → redémarrez.  
- Ouvrez HA Finances via le **panneau HA** (ingress), pas le port direct.  
- Le premier utilisateur récupère les données déjà présentes ; les suivants démarrent un espace vide.

## Accès réseau

- Usage normal : **ingress** / barre latérale (le nom HA sert aussi au message **Bonjour** sur l’accueil).  
- Port `8099` (HTTP) mappé (optionnel) : `http://…:8099` — pas d’auth HA automatique.  
- Port `8150` (HTTPS) si l’option **ssl** est activée : `https://votredomaine:8150`  
  1. Certificats dans `/ssl` (DuckDNS / Let’s Encrypt HA : souvent `fullchain.pem` + `privkey.pem`)  
  2. Configuration add-on → `ssl` = oui → redémarrer  
  3. Réseau → mapper `8150/tcp` (pas 8443 si ce port affiche déjà Home Assistant)  
  4. DNS vers l’IP du HA  
- Mono-espace : activez le verrouillage par mot de passe.  
- **Multi-utilisateur** : écran **Identifiant** (nom HA) + **mot de passe** de l’espace (après au moins une visite via le panneau HA).

## Pièges fréquents

- Utiliser `https://…:8099` : le 8099 est **HTTP** (ingress). Le HTTPS natif est sur **8150**.  
- Ouvrir `:8443` et retomber sur l’UI HA : conflit classique — 8443 est souvent Home Assistant, pas HA Finances.  
- `ssl` activé sans fichiers dans `/ssl` → l’add-on reste en HTTP seul (voir les logs).  
- Laisser `reset_lock` activé → le verrouillage disparaît à chaque redémarrage.  
- Se contenter de l’export CSV : ce n’est **pas** une sauvegarde complète.  
- Multi-utilisateur + port direct sans avoir jamais ouvert l’app via HA → « Identifiant inconnu ».  
- Oublier d’activer le verrouillage sur l’espace avant d’exposer le port.

---

**Navigation**

← [Précédent : Comptes avancés](Comptes-avances) · [Retour à l’accueil](Home)

