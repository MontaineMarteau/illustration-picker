# illustration-picker

[English](README.md)

Un skill pour Claude Code et d'autres agents de code. Il cherche des illustrations pour une slide, une section de document ou une page web, vous les fait choisir sur une planche dans votre navigateur, et garde le crédit et la licence de chaque image retenue.

![La planche de choix](docs/board-fr.png)

*Vignettes : Wikimedia Commons et Metropolitan Museum of Art, auteur et licence sous chaque carte.*

## Fonctionnement

1. **Vous demandez à votre agent** : « Trouve une illustration pour ma slide sur le biais du survivant. » L'agent écrit pour chaque emplacement une phrase sur ce que l'image doit montrer, et prévoit deux ou trois concepts.
2. **L'agent cherche** dans Wikimedia Commons, Openverse (images Creative Commons de Flickr, iNaturalist et d'autres fonds), le Metropolitan Museum et l'Art Institute of Chicago, xkcd, Unsplash, et les pages web trouvées par sa propre recherche. Les logos, vignettes, bannières et doublons sont écartés.
3. **Vous choisissez sur la planche.** Chaque candidat affiche sa source, son auteur, sa taille et une pastille d'usage : libre, crédit obligatoire, non commercial, droits à vérifier. L'agent signale ceux qu'il conseille et ne masque jamais les autres. Pour chaque emplacement, vous gardez une image, demandez une autre recherche, proposez une idée à chercher, ou décidez qu'il n'y aura pas d'image. Vous collez ensuite le récapitulatif dans la conversation.
4. **L'agent enregistre votre choix** : chaque image est copiée sous `<dossier>/<emplacement>.<ext>`, avec sa ligne de crédit dans `credits.json` et une ligne dans `SOURCES.md`. Il vous signale chaque image dont la licence limite l'usage.

La planche et les messages sont en français ou en anglais, selon la langue du navigateur et du système.

## Installation

### Claude Code

Dans Claude Code 2.1.275 ou plus récent :

```
/plugin install illustration-picker --marketplace MontaineMarteau/illustration-picker
```

Dans une version plus ancienne, deux commandes :

```
/plugin marketplace add MontaineMarteau/illustration-picker
/plugin install illustration-picker@illustration-picker
```

Dans l'application Claude pour ordinateur, un plugin s'ajoute par le bouton **+**, puis **Add plugins** ([documentation d'Anthropic](https://code.claude.com/docs/en/plugins/install)).

### Autres agents (format Agent Skills)

Le dossier `skills/illustration-picker` suit le format [Agent Skills](https://agentskills.io). Copiez-le dans le dossier de skills de votre agent :

| Agent | Dossier pour vous | Dossier pour un projet | Testé |
|---|---|---|---|
| OpenAI Codex | `~/.agents/skills/` | `.agents/skills/` | oui |
| GitHub Copilot | `~/.copilot/skills/` | `.github/skills/` | non |
| Cursor | | `.cursor/skills/` | non |

Codex lance les commandes dans un bac à sable sans accès réseau par défaut, et les scripts en ont besoin pour joindre les sources d'images. Ouvrez-le dans `~/.codex/config.toml` (`[sandbox_workspace_write]`, `network_access = true`), ou acceptez la commande quand Codex le demande.

### Prérequis

- **Python 3.10 ou plus récent**, sans autre paquet. Vérification : `python3 --version` (Mac, Linux) ou `py -3 --version` (Windows). Installation : [python.org](https://www.python.org/downloads/), ou `winget install Python.Python.3.12` sous Windows, ou `brew install python` sur Mac. Sur un Mac avec le Python de python.org, lancez une fois *Install Certificates.command*, dans le dossier Python des Applications.
- **Facultatif, photos Unsplash** : une Access Key obtenue sur [unsplash.com/developers](https://unsplash.com/developers) (créer une application, copier l'Access Key), dans la variable d'environnement `UNSPLASH_ACCESS_KEY`. Toutes les autres sources fonctionnent sans clé.

## Licences des images

| Pastille | Licences | Usage permis |
|---|---|---|
| libre | domaine public, CC0, licence Unsplash | tout usage, crédit apprécié |
| crédit obligatoire | CC BY, CC BY-SA | tout usage, avec la ligne de crédit |
| non commercial | CC BY-NC, xkcd | jamais dans un livrable vendu |
| droits à vérifier | images prises sur des pages web | demander l'accord de l'ayant droit, ou s'en tenir aux exceptions prévues par la loi (enseignement, citation) |

Les images des pages web sont les plus utiles pour une notion qui a un gabarit ou un geste (un canevas, un format d'atelier), et elles sont protégées par le droit d'auteur. L'outil le signale pour chacune ; la décision vous revient.

## Ce qui sort de votre ordinateur

Les mots de la recherche partent vers les sources utilisées, et les images en sont téléchargées : `commons.wikimedia.org`, `upload.wikimedia.org`, `api.openverse.org` et les hébergeurs d'images qu'il indique (comme `live.staticflickr.com`), `collectionapi.metmuseum.org`, `images.metmuseum.org`, `api.artic.edu`, `www.artic.edu`, `www.explainxkcd.com`, `xkcd.com`, `imgs.xkcd.com`, `api.unsplash.com`, `images.unsplash.com`, et les pages web données à la recherche. Rien d'autre : ni compte, ni statistiques. Le plugin n'a ni hook ni serveur ; il lance trois scripts Python quand l'agent les appelle.

## Fichiers produits

```
<dossier>/
  slide-3.jpg            l'image retenue pour l'emplacement « slide-3 »
  credits.json           ligne de crédit, licence, usage et origine de chaque image retenue
  SOURCES.md             les mêmes informations, en tableau
  _candidates/           tous les candidats et la planche ; à supprimer une fois le choix fini
```

## Limites

Version de décembre 2026, partagée en l'état. Les scripts dépendent d'API publiques qui changent : deux d'entre elles ont changé entre octobre et décembre 2026. Si une source ne répond plus, les autres continuent, et `python find_candidates.py --sources` indique les sources ouvertes.

Tests : `python -m unittest discover -s tests`, et `NETWORK=1 python -m unittest discover -s tests` pour les appels réels.

## Licence

Code sous licence MIT. Montaine Marteau, 2026.
