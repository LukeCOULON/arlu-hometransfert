# Hometransfer by ARLU

Service de transfert et de partage de fichiers à héberger sur sa propre machine.
L’interface reprend une approche volontairement sobre : fond blanc, contraste
noir/gris, bordures fines et pages aérées.

## Installation rapide

Prérequis : Python 3.10 ou supérieur et un accès Internet pendant l’installation.

```bash
python3 setup.py
```

L’installateur, basé sur `setup_template.py`, crée `.venv`, installe les
dépendances et le générateur QR natif, initialise SQLite, génère le modèle
`.env.example` puis prépare un `.env` avec une clé secrète aléatoire. Ces deux
fichiers de configuration sont créés localement par `setup.py`. Ensuite :

```bash
python start.py
```

Ouvrez `http://localhost:8080`. Le port, la version, l’adresse d’écoute, les
comptes administrateurs et la whitelist sont configurés au début de
[`start.py`](./start.py).

## Configuration des comptes réservés

Les noms d’administrateurs et de comptes sans limites sont inscrits dans
`ADMIN_USERS` et `WHITELIST_USERS`, au début de `start.py`. Les secrets ne sont
pas enregistrés dans ce fichier : ajoutez-les dans `.env` sous la forme
`nom=mot-de-passe` :

```dotenv
HOMETRANSFERT_ADMIN_PASSWORDS=admin=un-secret-long-et-unique
HOMETRANSFERT_WHITELIST_PASSWORDS=arlu=un-autre-secret-long-et-unique
```

Un nom réservé exige son secret au moment de l’inscription, afin qu’un tiers ne
puisse pas réclamer le compte administrateur ou whitelisté. Les mots de passe
utilisateurs sont stockés sous forme de hash.
Si un même compte est administrateur et whitelisté, son secret administrateur
est utilisé.

### Ajouter ou retirer un utilisateur

Depuis le dossier du projet, lancez la commande correspondant à l’opération.
Le script demande ensuite le nom de l’utilisateur et met à jour la liste
concernée au début de `start.py` :

```bash
python manage_users.py add-admin
python manage_users.py remove-admin
python manage_users.py add-whitelist
python manage_users.py remove-whitelist
```

Arrêtez le serveur avant la modification, puis redémarrez-le après. Lors d’un
ajout, ajoutez aussi le secret dans `.env` (`HOMETRANSFERT_ADMIN_PASSWORDS`
pour un administrateur ou `HOMETRANSFERT_WHITELIST_PASSWORDS` pour un utilisateur
whitelisté). Chaque compte réservé doit utiliser ce secret lors de son
inscription. Lors d’un retrait, supprimez aussi son entrée de mot de passe de
`.env`.

Retirer un nom d’une liste enlève les privilèges associés, mais ne supprime pas
le compte ni ses fichiers. S’il n’est plus dans aucune des deux listes, son
compte existant reste un compte standard et peut toujours se connecter.

Pour les QR codes accessibles hors de la machine, définissez l’adresse publique :

```dotenv
HOMETRANSFERT_PUBLIC_URL=https://transfert.exemple.fr
```

Cette adresse publique en HTTPS est également utilisée dans les métadonnées de
partage social. Les aperçus externes dépendent du service de messagerie et
peuvent rester en cache après une modification du fichier.

Configurez `HOMETRANSFERT_COOKIE_SECURE=1` lorsque le site est servi derrière
HTTPS. Ne publiez jamais `.env`.

## Fonctionnement

### Transferts temporaires

- Visiteur : 50 Mo maximum, lien valable 2 heures.
- Compte connecté : 150 Mo maximum, lien valable 2 jours.
- Compte whitelisté : pas de limite applicative de taille ni d’expiration.
- Le QR code encode le lien public du fichier et est généré localement par
  [native_qrcode_pygenerator](https://github.com/LukeCOULON/native_qrcode_pygenerator).
- Après l’envoi, la page de partage affiche un lien copiable et un bouton de
  partage. Ses métadonnées Open Graph incluent le nom et la taille du fichier ;
  une miniature JPEG 1200 × 630 de qualité réduite est générée pour les images,
  tandis que les autres fichiers affichent une carte ARLU. La miniature est
  dérivée sans conserver les métadonnées EXIF de la photo.
- Un utilisateur whitelisté peut afficher ou retirer ses fichiers de la liste
  d’accueil. La fonction d’affichage global peut être désactivée avec
  `SHOW_WHITELISTED_FILES_ON_HOME` dans `start.py`.

Les fichiers temporaires expirés sont supprimés lorsqu’une requête arrive sur
le site. Les transferts permanents restent sous la responsabilité de leur
propriétaire.

### Comptes et drive

L’inscription est ouverte. Un compte standard peut transférer des fichiers
jusqu’à 150 Mo et dispose d’un drive de 10 Go. Le bouton **Partager** active ou
désactive un lien public sur un document du drive ; le lien peut être révoqué
à tout moment. Les comptes whitelistés n’ont pas de quota ni d’expiration.

Le thème suit le réglage clair/sombre de l’appareil au premier accès. Le bouton
**Mode sombre** / **Mode clair** permet de choisir un thème, mémorisé dans le
navigateur.

Sur iPhone/iPad, le bouton **Télécharger le fichier** fournit le type MIME du
fichier ainsi que les réponses HTTP partielles attendues par Safari. Si iOS ouvre
un aperçu, utilisez **Partager → Enregistrer dans Fichiers**.

### Administration

Un compte dont le nom figure dans `ADMIN_USERS` voit la rubrique
**Administration**. Elle affiche le stockage des fichiers encore présents et,
pour les sept derniers jours (UTC), les tailles des ajouts et les octets reçus
et envoyés par l’application. Les transferts sortants sont comptabilisés au
démarrage du téléchargement ; le compteur ne mesure pas le trafic des autres
services de la machine.

## Mise à jour

```bash
python update.py
```

Le script lit la branche par défaut de
`github.com/lukecoulon/arlu-hometransfert`, télécharge l’archive, met à jour les
fichiers applicatifs et les dépendances. Il préserve `.env`, les paramètres
personnels de `start.py` (seule la version du projet est actualisée), les
données, les journaux, l’environnement Python et `setup_template.py`.

Le dépôt doit être public ou accessible sans authentification et contenir au
moins un commit sur sa branche par défaut. S’il est privé, vide ou inaccessible,
la mise à jour s’arrête avec une erreur explicite. Au moment de la préparation
de cette version, `arlu-hometransfert` existe sur GitHub mais son dépôt est
vide ; la mise à jour fonctionnera après publication du code.

## Désinstallation

Depuis le dossier du projet, lancez `python uninstall.py` avec le Python système
(pas celui de `.venv`) et confirmez en saisissant `DESINSTALLER`. Le script
retire les fichiers Hometransfer, `.venv`, `.env` et les journaux, tout en
conservant `setup_template.py` et le dossier `data/`.

Pour supprimer aussi les comptes, la base et les fichiers personnels :

```bash
python uninstall.py --purge-data
```

L’option `--purge-data` efface définitivement `data/`. En automatisation,
utilisez `--yes`; l’effacement des données requiert les deux options
`--yes --purge-data`. Arrêtez d’abord le serveur Hometransfer.

## Données et sauvegardes

- Base SQLite : `data/hometransfert.sqlite3`
- Fichiers temporaires : `data/uploads/`
- Drive : `data/drive/`
- Journaux d’installation : `logs/`

Arrêtez le service et sauvegardez le répertoire `data/` pour conserver les
comptes, statistiques et fichiers. Les liens ne doivent pas être considérés
comme un mécanisme de chiffrement : le partage est public pour quiconque
possède le lien.

Pour rendre le service accessible depuis Internet, utilisez HTTPS derrière un
proxy inverse et configurez les limites d’envoi de ce proxy. Le serveur de
développement Flask intégré convient à un usage personnel ou sur un réseau
maîtrisé ; pour une exposition publique, utilisez un serveur WSGI de production.

## Développement

```bash
.venv/bin/python -m unittest discover -s tests -v
```
