# Guide d’utilisation

## Envoyer un fichier

1. Ouvrez la page d’accueil.
2. Choisissez le fichier.
3. Cliquez sur **Créer un lien**.
4. La page de partage présente le nom du fichier, sa taille, un aperçu, et un
   lien direct. Cliquez sur **Copier** ou **Partager** pour l’envoyer. Le QR
   code peut aussi être ouvert ou enregistré.

Les photos ont une miniature JPEG réduite pour l’aperçu de la page et les
cartes de lien social. Les autres formats affichent une carte ARLU contenant le
nom et la taille. Pour que les services externes puissent récupérer l’aperçu,
configurez `HOMETRANSFERT_PUBLIC_URL` avec l’adresse HTTPS publique du site.

Sur iPhone/iPad, touchez **Télécharger le fichier**. Si Safari affiche le
document dans un aperçu au lieu de le télécharger, ouvrez le menu de partage
iOS et choisissez **Enregistrer dans Fichiers**.

Sans compte, la limite est de 50 Mo et le lien expire après deux heures. Après
connexion, la limite de transfert passe à 150 Mo et le lien expire après deux
jours. Les fichiers des comptes whitelistés n’expirent pas et ne sont pas
limités par l’application.

## Créer et utiliser un compte

Choisissez **Créer un compte**, puis saisissez un nom de 3 à 32 caractères
(lettres, chiffres, tiret ou tiret bas) et un mot de passe d’au moins 12
caractères. Les noms réservés par l’administrateur nécessitent le secret
configuré dans `.env`.

La page **Mon espace** regroupe les transferts faits en étant connecté et le
drive. Les liens de transfert ne sont pas modifiables après leur création.

## Utiliser le drive

Ajoutez un document dans le panneau **Mon drive**. Le drive conserve le fichier
jusqu’à sa suppression par son propriétaire. Un compte standard dispose de
10 Go ; le quota est calculé à partir de la taille totale des fichiers du drive.

Cliquez sur **Partager** pour créer un lien public. Le même bouton désactive le
lien lorsqu’il est déjà actif. La désactivation rend immédiatement le lien
inutilisable. Le bouton **Supprimer** efface le document et son lien.

## Publier un transfert whitelisté sur l’accueil

Les transferts whitelistés sont privés par défaut et ne figurent pas sur la
page d’accueil. Dans **Mes transferts**, le propriétaire peut cliquer sur
**Afficher sur l’accueil** ; un nouveau clic les retire de cette liste. Le
partage par lien reste actif indépendamment de cette visibilité. La liste
complète peut aussi être désactivée par l’opérateur dans `start.py`.

## Administration

Les utilisateurs définis dans `ADMIN_USERS` voient la page **Administration**.
Elle indique :

- le volume total des fichiers encore stockés ;
- les volumes reçus et envoyés par Hometransfer pour chacun des sept derniers
  jours ;
- le volume ajouté chaque jour, utilisé comme indicateur du stockage ajouté.

Toutes les dates sont affichées en UTC. Il s’agit du trafic de cette application,
pas du compteur réseau système.

## Lancer et arrêter le service

Depuis le dossier du projet :

```bash
python start.py
```

Arrêtez-le avec `Ctrl+C`. Modifiez `HOST` et `PORT` en haut de `start.py` si
nécessaire. Le fichier `.env` contient la clé de session et les secrets des
comptes réservés ; protégez-le et sauvegardez-le séparément.

Le thème suit automatiquement le réglage clair/sombre du téléphone ou de
l’ordinateur. Le bouton dans la barre de navigation permet de changer le thème ;
le choix est mémorisé dans le navigateur.

## Expiration et maintenance

Le nettoyage des fichiers temporaires expirés s’effectue lors des requêtes
web. Si le service ne reçoit plus de requêtes, les fichiers expirés peuvent
rester sur le disque jusqu’à la prochaine visite. Pensez à sauvegarder `data/`
et à contrôler l’espace libre de la machine.

## Désinstaller Hometransfer

Arrêtez le serveur, puis depuis le dossier du projet lancez `python uninstall.py`
avec le Python système. Confirmez en tapant `DESINSTALLER`. Le script supprime
l’application, `.venv`, `.env` et les journaux ; il conserve `setup_template.py`
et `data/` par défaut.

Pour supprimer également la base de données, les comptes et les fichiers stockés,
utilisez `python uninstall.py --purge-data`. Cette option est destructive et
supprime définitivement le dossier `data/`.
