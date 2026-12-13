# HA Finances — documentation

## Utilisation

1. Créez un ou plusieurs **comptes** (courant, épargne, crédit…).
2. Ajoutez des **transactions** : dépense, recette ou **virement** entre deux comptes de même devise.
3. Classez-les avec des **catégories** (et sous-catégories) et jusqu’à **5 étiquettes** par transaction (menu *Paramètres* en haut à droite, section *Organisation*).
4. Retrouvez-les avec la **recherche et les filtres** (texte, compte, type, catégorie, étiquette, période).
5. Définissez des **budgets** (onglet *Budgets*) pour limiter vos dépenses par catégorie.
6. L’onglet **Accueil** résume le mois : solde total, revenus, dépenses, un bloc **Activité** (échéances à venir + dernières transactions), budgets les plus consommés et répartition par catégorie.
7. L’onglet **Stats** analyse une période au choix (mois, 3, 6 ou 12 mois, année, dates personnalisées), pour tous les comptes ou un seul : revenus, dépenses, résultat et taux d’épargne, répartition des dépenses ou revenus par catégorie (avec sous-catégories et accès aux transactions), barres mois par mois et courbe d’évolution du solde. Comme sur l’accueil, les virements, les comptes clôturés et les comptes *Hors analyse* sont ignorés, sauf si vous choisissez ce compte précis.

## Comptes

- Un compte a une **banque** (optionnelle, les comptes d’une même banque sont regroupés avec un sous-total), un **nom**, un type, une devise, un solde initial, une **couleur** et des notes. L’onglet *Comptes* résume **Liquidité** (comptes courants), **Épargne**, **Crédit** (cartes et prêts : montants dus) et **Patrimoine** (actifs − crédit).
- **Options avancées** :
  - *Découvert autorisé* et *Montant maximum* : informatifs, affichés sur le compte. Ils ne bloquent aucune transaction.
  - *Hors analyse* : le compte reste utilisable mais est ignoré dans le solde total (accueil et onglet Comptes), les revenus et dépenses du mois, la répartition par catégorie et les budgets.
- **Clôturer** un compte le range dans la section *Comptes clôturés* : il n’est plus compté dans le solde total et ne peut plus recevoir de nouvelles transactions ni de virements. Son historique reste consultable et modifiable, et reste compté dans les statistiques (sauf s’il est aussi hors analyse). *Réactiver* annule la clôture.

- **Page d’un compte** : un clic sur une carte de compte ouvre sa page. Elle affiche les caractéristiques, le solde actuel avec une jauge (par rapport au montant maximum, ou découvert utilisé si le solde est négatif), les revenus et dépenses du mois (navigation mois par mois, virements exclus), les boutons Modifier / Clôturer / Supprimer, un bouton **+ Ajouter une transaction** déjà réglé sur ce compte, et la liste de ses transactions avec recherche et filtre de période. Le bouton **Prévisionnel** projette le solde sur 6 mois à partir des échéances planifiées du compte et des restes de budgets de même devise (sans double-compter les dépenses déjà planifiées). Touchez de nouveau l’onglet *Comptes* pour revenir à la liste.

### Cartes de crédit et prêts

Le solde reste **signé** (solde initial + écritures) : une dépense diminue le solde. L’affichage est adapté au type.

- **Carte de crédit** : le montant mis en avant est l’**encours** (ce que vous devez). Convention : achats = dépenses. Vous pouvez cocher *Hors analyse* si vous ne voulez pas que l’encours diminue le solde total affiché, tout en suivant la carte dans Comptes. Deux modes :
  - *Crédit renouvelable* (défaut) : le **plafond** est la réserve (cœur du montant). À la création : compte de prélèvement, mensualité, 1ʳᵉ échéance (assurance et **TAEG** optionnels) — une **dette liée** est créée comme pour un prêt, sans échéancier d’amortissement. Avec un TAEG, *Rembourser* préremplit capital / intérêts / assurance (intérêts indicatifs ≈ encours × TAEG/12). Sur la fiche : *Rembourser* (seul le capital réduit l’encours), *Planifier* (mensualité liée, coche ✓), et une **fin estimée** si la mensualité est maintenue sur l’encours actuel.
  - *Débit différé* : compte de prélèvement et jour de débit (1–28) ; le plafond est optionnel (limite de paiement). *Planifier* crée un virement mensuel (compte → carte) à montant indicatif ; à chaque *Valider*, le montant est prérempli avec l’encours du moment (ajustable).
- **Prêt / emprunt** : saisissez ce qui figure sur l’échéancier banque — **capital**, **mensualité** (prélèvement habituel), **assurance incluse**, **durée**, date de **1ʳᵉ échéance**, et si besoin une **1ʳᵉ mensualité** différente (prorata). Une **dette liée** est créée automatiquement. L’échéancier en découle (taux déduit en interne, sans saisir de TAEG) : *Rembourser* préremplit capital / intérêts / assurance. *Planifier* crée un paiement planifié lié (coche ✓ une fois fait) ; *Rapprocher* associe un planifié créé avant le compte. Seul le **capital** réduit le reste dû. Sans mensualité/durée, le remboursement reste un montant unique en capital.

## Budgets

- Un budget a un montant, une devise et une ou plusieurs catégories de dépenses. Choisir une catégorie principale inclut ses sous-catégories. Sans catégorie, il couvre toutes les dépenses.
- **Chaque mois** : le budget se renouvelle automatiquement. Option *Reporter le reste non dépensé* : ce qui n’a pas été dépensé s’ajoute au mois suivant (jamais de report négatif).
- **Période précise** : le budget couvre des dates choisies (ex. des vacances). Il apparaît dans tous les mois qu’elles touchent et n’a pas de report.
- Seules les dépenses comptent : les virements et les recettes sont ignorés, ainsi que les comptes d’une autre devise ou marqués *Hors analyse*.
- Alertes visuelles : orange à partir de 80 % du montant disponible, rouge au-delà de 100 %. L’accueil indique le nombre de budgets à surveiller.
- Si toutes les catégories d’un budget sont supprimées, il s’applique de nouveau à toutes les dépenses.

## Paiements planifiés

Menu *Paramètres* › *Paiements planifiés*. Sur l’accueil, la section **À venir** du panneau *Activité* rappelle les échéances du mois affiché (mois en cours par défaut, navigation avec les flèches de l’accueil). Les échéances en retard y figurent toujours, et le solde prévu va jusqu’à la fin du mois (masqué pour un mois passé).

- Un paiement planifié est une dépense, une recette ou un virement avec compte, montant, catégorie et étiquettes. Il se répète **une fois, chaque jour, semaine, mois, trimestre ou année** (avec un pas, par exemple « toutes les 2 semaines »), jusqu’à une date de fin ou après un nombre d’échéances, ou sans fin. Les dates en fin de mois sont ajustées (le 31 devient le 28 en février).
- **Rien n’est créé automatiquement.** Chaque échéance est *proposée* : *Valider* crée la transaction (montant et date modifiables avant de valider), *Passer* l’ignore. Une échéance dépassée apparaît *En retard*. Les échéances se valident dans l’ordre.
- *En pause* suspend un paiement sans le supprimer. Supprimer un paiement conserve les transactions déjà créées. Changer la première échéance ou la fréquence repart de zéro.
- **Prévision du solde** à 30, 60 ou 90 jours : solde actuel plus les échéances à venir (les échéances en retard comptent aujourd’hui), pour tous les comptes ou un seul. Les virements entre comptes s’annulent sur l’ensemble.
- **Échéances** : un sélecteur de mois (‹ ›, mois en cours par défaut) partagé par la vue *Liste* et la vue *Calendrier*. La liste affiche d’abord les échéances en retard, puis celles du mois ; le calendrier marque les échéances de chaque jour.

## Saisie rapide : reprise automatique et modèles

- **Reprise automatique** (nouvelle dépense ou recette uniquement) : le champ *Description* propose les libellés déjà utilisés. Quand le libellé saisi correspond à un libellé connu (sans tenir compte des majuscules), la **catégorie** et les **étiquettes** de la dernière transaction portant ce libellé sont préremplies, avec la mention « Repris de la dernière transaction ». Tout reste modifiable, et ce que vous avez choisi à la main (ou fourni par un modèle) n’est jamais écrasé.
- **Budget** : sous la catégorie d’une dépense, une ligne indique ce qu’il reste du budget concerné (ex. « Budget Courses : reste 120,00 € sur 300,00 € »), pour le mois de la date saisie et la devise du compte. Un budget s’applique s’il couvre la catégorie (ou sa catégorie parente) ou toutes les dépenses.
- **Modèles** : une transaction type (type, comptes, montant facultatif, description, catégorie, étiquettes). Dans le formulaire « + », la liste *Modèle* préremplit tout sauf la date (aujourd’hui). Créez un modèle depuis le menu « ⋯ » d’une transaction (*Enregistrer comme modèle*) ou depuis *Paramètres* › *Modèles* (modifier, supprimer, nouveau modèle). Supprimer un compte supprime ses modèles ; supprimer une catégorie la retire des modèles.

## Détails

- Le solde d’un compte = solde initial + somme de toutes ses écritures (virements inclus).
- Un virement crée deux écritures liées (sortie et entrée). Elles sont exclues des revenus et dépenses du mois sur un compte courant, mais comptées dans **Virements nets** et **Variation du solde**. Sur un compte **épargne**, le mois affiche **Versements** / **Retraits** / **Variation** (virements inclus). Modifier ou supprimer l’une des deux écritures agit sur les deux.
- À l’**import CSV** d’un compte épargne en virement, si le compte pair a déjà la même écriture (date proche, montant opposé), elle est **rattachée** au lieu d’être recréée. *Paramètres › Données › Réparer les virements en double* supprime d’éventuels cash encore en doublon.
- Supprimer un compte efface ses transactions. Si le compte avait des virements, l’écriture de l’autre compte est conservée comme une recette ou une dépense simple, pour ne pas fausser son solde.
- Supprimer une catégorie retire la catégorie des transactions concernées. Ses sous-catégories deviennent des catégories principales.
- Les catégories par défaut sont créées au premier démarrage. Les catégories saisies en texte libre dans les versions 1.0.x sont converties automatiquement.

## Import / Export

Menu *Paramètres* › *Import / Export*.

### JSON (espace complet)

- **Exporter JSON** télécharge une sauvegarde complète de l’espace courant (comptes, transactions, budgets, planifiés, modèles, objectifs/dettes, etc.).
- **Importer JSON** remplace entièrement l’espace courant avec le fichier fourni (confirmation demandée).

### CSV (opérations)

- **Exporter CSV** : format natif `date,type,amount,description,category` (virements exclus).
- **Importer CSV** : relevé banque ou fichier natif. Choisissez le compte cible, le séparateur / décimale / format de date, puis associez les colonnes (`date`, `libellé`, montant signé **ou** débit/crédit). L’aperçu signale les lignes OK, les doublons **dans le fichier** ou **déjà en base** (même date + montant + libellé), et les erreurs. Cochez les lignes à importer (les doublons sont décochés par défaut ; vous pouvez les forcer). Catégorie optionnelle : match exact sur le nom, sinon vide.
- Pas de sync bancaire ni d’OFX dans cette version.

En mode multi-utilisateur, l’import/export s’applique à l’espace de l’utilisateur connecté via ingress.

## Données

Fichier SQLite : `/data/wallet.db` (volume persistant de l’add-on). Le schéma est versionné et mis à jour automatiquement au démarrage, sans perte de données.

## Sécurité : verrouillage par mot de passe

Le verrouillage est **désactivé par défaut**. Pour l’activer, ouvrez **Paramètres** (engrenage en haut à droite) > **Sécurité** > **Verrouillage** (une page dédiée s’ouvre), choisissez un mot de passe (ou un code PIN, 4 caractères minimum) et la durée d’inactivité avant verrouillage (1 minute à 1 heure).

- Une fois activé, un écran de déverrouillage s’affiche à l’ouverture et après la durée d’inactivité choisie. Quand l’application repasse au premier plan (par exemple sur iPhone), le verrouillage s’applique aussi si la durée est dépassée.
- Le contrôle est fait par le serveur : sans déverrouillage, l’API refuse toutes les requêtes de données.
- Depuis la page Sécurité, vous pouvez verrouiller tout de suite, changer le mot de passe ou la durée, ou désactiver le verrouillage (le mot de passe actuel est demandé).
- Après plusieurs mots de passe erronés consécutifs, les tentatives sont temporairement bloquées.
- Le mot de passe est stocké sous forme de hash (scrypt), jamais en clair.
- **Mot de passe oublié** : dans la configuration de l’add-on, activez l’option **reset_lock** et redémarrez l’add-on. Le verrouillage est supprimé, les données ne sont pas touchées. Désactivez ensuite l’option, sinon le verrouillage sera supprimé à chaque démarrage.
- **Face ID sur iPhone** : l’application Home Assistant propose son propre verrouillage (Réglages > Application compagnon > Sécurité). Il protège toute l’application HA, donc aussi HA Finances.
- Limite : ce verrouillage protège l’interface contre quelqu’un qui a accès à Home Assistant. Il ne chiffre pas le fichier `/data/wallet.db`.

## Objectifs et dettes

Menu *Paramètres* › *Objectifs et dettes*. Un résumé apparaît aussi sur l’accueil.

- **Objectifs** : une cagnotte liée à un **compte** (souvent une épargne). La progression suit le **solde actuel** du compte par rapport au montant cible. Échéance et couleur optionnelles. Supprimer le compte supprime ses objectifs.
- **Dettes** : crédits ou emprunts entre particuliers (sans compte, ou suivi détaillé). Direction *Je dois* / *On me doit*, contrepartie, montant initial, reste dû, devise, échéance ; taux / durée / assurance optionnels pour un échéancier. Un compte de type *Prêt* crée déjà sa dette à l’enregistrement ; ici vous gérez l’historique et les dettes sans compte. *Rembourser* peut découper capital / intérêts / assurance. Sans compte lié, seul le reste dû est mis à jour.

## Multi-utilisateur (1 utilisateur Home Assistant = 1 espace)

Désactivé par défaut : tous les utilisateurs HA partagent la même base.

Pour l’activer : **Paramètres → Modules complémentaires → HA Finances → Configuration**, cochez **multi_user**, enregistrez et **redémarrez** l’add-on.

- Chaque utilisateur Home Assistant dispose de son propre fichier SQLite (`/data/spaces/<id>/wallet.db`) : comptes, budgets, verrouillage, etc. sont isolés.
- L’identité vient des en-têtes d’ingress (`X-Remote-User-Id`, nom / display name). L’accueil affiche **Bonjour, {nom}.** quand l’identité est connue.
- Accès recommandé : panneau Home Assistant (ingress).  
- **Port direct `:8099` en multi-utilisateur** : écran Identifiant + mot de passe. L’identifiant est le nom d’utilisateur HA (ou le display name) déjà vu au moins une fois via ingress ; le mot de passe est celui du **verrouillage de cet espace** (à activer une première fois depuis le panneau HA).
- Au moment de l’activation, le **premier** utilisateur qui ouvre l’application récupère les données déjà présentes (`/data/wallet.db`). Les suivants démarrent un espace vide (catégories par défaut).
- L’interface affiche « Espace de … » pour confirmer l’espace courant.

## Options

- `reset_lock` (désactivé par défaut) : supprime le verrouillage par mot de passe au démarrage. À utiliser uniquement en cas d’oubli du mot de passe. En mode multi-utilisateur, le verrouillage de **tous** les espaces est retiré.
- `multi_user` (désactivé par défaut) : active un espace de données séparé par utilisateur Home Assistant (voir ci-dessus).
- `ssl` (désactivé par défaut) : active un serveur **HTTPS** sur le port **8150** avec les certificats Home Assistant montés dans `/ssl` (pas 8443 : ce port est souvent déjà celui de l’UI HA).
- `certfile` / `keyfile` (défaut `fullchain.pem` / `privkey.pem`) : noms des fichiers sous `/ssl` (ceux produits par DuckDNS / Let’s Encrypt HA, etc.).

## Communauté

- **Tutoriels** (guides pas à pas) : [Wiki GitHub](https://github.com/Adriendlh6/haos-wallet/wiki) — aussi via *Paramètres* › *Communauté* › *Tutoriels (wiki)*.  
- Bugs, idées et questions : [Issues GitHub](https://github.com/Adriendlh6/haos-wallet/issues).  

Ce fichier reste la **référence produit** détaillée ; le wiki est pensé pour démarrer et tutorier.

## Accès

L’application écoute sur le port `8099` en **HTTP** (ingress HA + accès direct HTTP). Le chemin d’ingress du type `/9e59e8e3_wallet` inclut un **hash de dépôt** fixé par Home Assistant ; il n’est pas configurable. Le TLS ne peut pas être activé sur 8099 sans casser l’ingress.

**Accès direct HTTP (optionnel)** : fiche de l’add-on → **Réseau**, mappez `8099/tcp` → ouvrez `http://<IP-HA>:8099`.

**Accès direct HTTPS avec nom de domaine (optionnel)** :

1. Disposez de certificats dans `/ssl` (add-on DuckDNS, Let’s Encrypt, etc. — souvent `fullchain.pem` + `privkey.pem`).
2. Dans **Configuration** de HA Finances : activez `ssl` (ajustez `certfile` / `keyfile` si besoin) → **Enregistrer** → **Redémarrer**.
3. Dans **Réseau**, mappez `8150/tcp` (ex. hôte `8150`). Ne mappez pas sur **8443** si ce port ouvre déjà l’UI Home Assistant.
4. Pointez un DNS A/AAAA vers l’IP de votre HA.
5. Ouvrez `https://votredomaine:8150` (pas `:8099` ni `:8443` si 8443 = HA).

- L’accès direct **ne passe pas** par l’auth Home Assistant ni les en-têtes ingress.
- Avec **multi-utilisateur**, le port direct demande **identifiant HA + mot de passe** de l’espace. Préférez le panneau HA au quotidien.
- Sur Internet / LAN exposé : activez le **verrouillage par mot de passe**.
