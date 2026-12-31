# illustration-picker

[English](README.md)

Un skill pour Claude Code et d'autres agents de code. Il cherche des illustrations pour une slide, une section de document ou une page web, vous les fait choisir sur une planche dans votre navigateur, et garde le crédit et la licence de chaque image retenue.

![La planche de choix](docs/board-fr.png)

*À gauche, votre présentation ; à droite, les images trouvées. L'image sous la souris s'essaie dans la vraie slide ; un clic la choisit. Images : Metropolitan Museum of Art et Art Institute of Chicago, domaine public.*

## Fonctionnement

1. **Vous demandez à votre agent** : « Trouve une illustration pour ma slide sur le biais du survivant. » L'agent écrit pour chaque emplacement une phrase sur ce que l'image doit montrer, et prévoit deux ou trois concepts.
2. **L'agent cherche** dans Wikimedia Commons, Openverse (images Creative Commons de Flickr, iNaturalist et d'autres fonds), le Metropolitan Museum et l'Art Institute of Chicago, xkcd, Unsplash, Pixabay, et les pages web trouvées par sa propre recherche. Les logos, vignettes, bannières et doublons sont écartés.
3. **Vous choisissez sur la planche**, un emplacement à la fois. Passez sur une image pour l'essayer dans sa slide, cliquez pour la choisir. Vous pouvez la recadrer, la passer en noir et blanc ou la teinter, écarter celles dont vous ne voulez pas, en demander d'autres du même style, glisser une image vers un autre emplacement, ou dire qu'il n'y aura pas d'image. La licence de l'image affichée est écrite sous la slide : libre, crédit obligatoire, non commercial, droits à vérifier. L'agent marque d'une étoile celles qu'il conseille et ne masque jamais les autres. Vous collez ensuite le récapitulatif dans la conversation.
4. **L'agent enregistre votre choix** : chaque image est copiée sous `<dossier>/<emplacement>.<ext>`, avec votre cadrage et votre couleur, sa ligne de crédit dans `credits.json` et une ligne dans `SOURCES.md`. Il vous signale chaque image dont la licence limite l'usage.

La planche et les messages sont en français ou en anglais, selon la langue du navigateur et du système.

### Voir l'image à sa place

- **Une slide** : donnez votre `.pptx` à l'agent. Avec PowerPoint sous Windows, la planche montre vos vraies slides. Un emplacement nommé `slide-3` est la slide 3. Sans PowerPoint, l'image s'affiche seule.
- **Une page web ou un article** : donnez à l'agent une capture de chaque endroit où l'image paraît (haut de l'article, liste des articles, carte de partage). Vous choisissez une fois et vous la voyez partout.
- **Un jeu de logos ou de badges** : plusieurs images peuvent être gardées pour un même emplacement.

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

### Mettre à jour

La version 2.0.0 remplace la planche de choix ; le détail est dans [CHANGELOG.md](CHANGELOG.md) (en anglais). Dans Claude Code, lancez `/plugin marketplace update illustration-picker`, puis `/reload-plugins`. Les mises à jour ne sont pas automatiques pour une marketplace ajoutée par vous : activez-les dans `/plugin`, onglet Marketplaces. Pour rester sur une version, ajoutez la marketplace avec son numéro : `/plugin marketplace add MontaineMarteau/illustration-picker#v1.0.0`.

### Autres agents (format Agent Skills)

Le dossier `skills/illustration-picker` suit le format [Agent Skills](https://agentskills.io). Copiez-le dans le dossier de skills de votre agent, et copiez-le à nouveau pour mettre à jour :

| Agent | Dossier pour vous | Dossier pour un projet | Testé |
|---|---|---|---|
| OpenAI Codex | `~/.agents/skills/` | `.agents/skills/` | oui |
| GitHub Copilot | `~/.copilot/skills/` | `.github/skills/` | non |
| Cursor | | `.cursor/skills/` | non |

Codex lance les commandes dans un bac à sable sans accès réseau par défaut, et les scripts en ont besoin pour joindre les sources d'images. Acceptez la commande quand Codex le demande ; `network_access = true` dans `~/.codex/config.toml` (`[sandbox_workspace_write]`) fonctionne aussi, mais ouvre le réseau à toutes les commandes de toutes les sessions.

### Prérequis

- **Python 3.10 ou plus récent**. La recherche, la planche et les crédits ne demandent aucun autre paquet. Vérification : `python3 --version` (Mac, Linux) ou `py -3 --version` (Windows). Installation : [python.org](https://www.python.org/downloads/), ou `winget install Python.Python.3.13` sous Windows, ou `brew install python` sur Mac. Sur un Mac avec le Python de python.org, lancez une fois *Install Certificates.command*, dans le dossier Python des Applications.
- **Facultatif, recadrage et couleurs** : `pip install -U pillow` (10.3 ou plus récent). Sans lui, la planche les masque.
- **Facultatif, vos vraies slides** : PowerPoint sous Windows, et `pip install -U pillow python-pptx pywin32`. Une copie du deck est exportée ; le vôtre n'est jamais ouvert.
### Clés (facultatif)

Cinq sources fonctionnent sans clé : les pages web, Wikimedia Commons, Openverse, les musées et xkcd. Deux demandent votre propre clé, gratuite :

- **Unsplash**, pour les photos : créez un compte, puis une application sur [unsplash.com/oauth/applications](https://unsplash.com/oauth/applications), et copiez son *Access Key*.
- **Pixabay**, surtout pour les dessins : créez un compte, puis copiez la clé affichée sur [pixabay.com/api/docs](https://pixabay.com/api/docs/).

Écrivez-les dans un fichier nommé `.illustration-picker.json`, dans votre dossier personnel (`C:\Users\<vous>` sous Windows, `/Users/<vous>` sur Mac) :

```json
{"keys": {"unsplash": "votre Access Key", "pixabay": "votre clé"}}
```

Sur Mac ou Linux, `chmod 600 ~/.illustration-picker.json` réserve le fichier à vous seul. Ne collez jamais une clé dans la conversation avec votre agent. Les variables d'environnement `UNSPLASH_ACCESS_KEY` et `PIXABAY_API_KEY` fonctionnent aussi. `python find_candidates.py --sources` indique les sources ouvertes.

### Réglages

Aucun n'est nécessaire. Pour utiliser vos couleurs, ou garder toujours la même langue, écrivez `~/.illustration-picker.json` :

```json
{"lang": "fr", "colours": {"charte": "#007F9E"}}
```

Vos couleurs remplacent les quatre proposées par défaut. Le fichier nommé par la variable `ILLUSTRATION_PICKER_SETTINGS` est lu par-dessus : un projet peut avoir ses propres réglages, et garder vos clés. Dans un dossier synchronisé avec un cloud, `"candidates": "D:/cache/candidats"` garde les images candidates et la planche hors de ce dossier : seules les images retenues sont écrites dans votre projet. Les autres réglages sont listés en tête de `scripts/settings.py` ; un fichier inutilisable arrête les scripts en disant pourquoi.

### Proxy

Sur un réseau d'entreprise ou d'hôpital où seul le proxy connaît les adresses extérieures, les sources intégrées fonctionnent telles quelles. Les pages web et les images d'Openverse demandent `"trust_proxy": true` dans le fichier de réglages : un nom que votre ordinateur ne peut pas vérifier part alors au proxy, et ce sont ses règles qui décident de ce qui est joignable, machines internes de l'entreprise comprises.

## Licences des images

| Pastille | Licences | Usage permis |
|---|---|---|
| libre | domaine public, CC0, licences Unsplash et Pixabay | tout usage, crédit apprécié |
| crédit obligatoire | CC BY, CC BY-SA | tout usage, avec la ligne de crédit |
| non commercial | CC BY-NC, xkcd | jamais dans un livrable vendu |
| droits à vérifier | images prises sur des pages web | demander l'accord de l'ayant droit, ou s'en tenir aux exceptions prévues par la loi (enseignement, citation) |

Les images des pages web sont les plus utiles pour une notion qui a un gabarit ou un geste (un canevas, un format d'atelier), et elles sont protégées par le droit d'auteur. L'outil le signale pour chacune ; la décision vous revient.

## Ce qui sort de votre ordinateur

Les mots de la recherche partent vers les sources utilisées, et les images en sont téléchargées : `commons.wikimedia.org`, `upload.wikimedia.org`, `thumb.wikimedia.org`, `api.openverse.org` et les hébergeurs d'images qu'il indique (comme `live.staticflickr.com`), `collectionapi.metmuseum.org`, `images.metmuseum.org`, `api.artic.edu`, `www.artic.edu`, `www.explainxkcd.com`, `xkcd.com`, `imgs.xkcd.com`, `api.unsplash.com`, `images.unsplash.com`, `pixabay.com`, les pages web données à la recherche, et les serveurs où sont rangées leurs images (redirections comprises) ; seules des adresses sur internet sont ouvertes, jamais votre ordinateur ni votre réseau local. Derrière un proxy, c'est lui qui a le dernier mot sur l'adresse. Rien d'autre : ni compte, ni statistiques. Le plugin n'a ni hook ni serveur ; il lance trois scripts Python quand l'agent les appelle.

## Fichiers produits

```
<dossier>/
  slide-3.jpg            l'image retenue pour l'emplacement « slide-3 »
  credits.json           ligne de crédit, licence, usage et origine de chaque image retenue
  SOURCES.md             les mêmes informations, en tableau
  _candidates/           tous les candidats et la planche ; à supprimer une fois le choix fini
```

## Limites

Version 2.2.0, décembre 2026, partagée en l'état. Les scripts dépendent d'API publiques qui changent : deux d'entre elles ont changé entre octobre et décembre 2026. Si une source ne répond plus, les autres continuent, et `python find_candidates.py --sources` indique les sources ouvertes.

## Utiliser depuis Python

Un programme qui enveloppe les scripts (ses propres commandes, ses propres noms sur le disque) les appelle comme une bibliothèque. Ces noms sont maintenus et suivent le numéro de version :

- `settings.configure(files, **values)` : les réglages du processus ; `"format"` donne d'autres noms sur le disque, `"options"` d'autres noms aux options citées dans les messages, `"text"` d'autres mots sur la planche, `"generic_folders"` d'autres noms de dossiers qui ne nomment pas une planche.
- `sources.SOURCES`, `sources.from_pages()`, `from_commons()`, `from_museums()`, `from_openverse()`, `from_xkcd()`, `from_unsplash()`, `from_pixabay()`, `sources.sources_status()` : les recherches.
- `find_candidates.gather(dest, slot, candidates, what, concept, keep)` : télécharger et enregistrer.
- `build_board.build(dest, title, deck=, content=, anew=)`, `slides.prepare(dest, deck, notes, redo, exporter)` : la planche, avec des slides exportées par PowerPoint ou par votre propre `exporter(copy, folder)`.
- `summary.parse(text)`, `keep_choices.record_summary(dest, text)`, `keep_choices.record_choices(dest, pairs, header, redo)`, `keep_choices.notify_unsplash(candidate, name)` : l'enregistrement.
- `net.fetch()`, `net.fetch_with_headers()` : un téléchargement avec les contrôles de l'outil, pour une source à vous.

## Contribuer

`python -m unittest discover -s tests` lance les tests ; la page demande `pip install playwright "pillow>=10.3" python-pptx` et `playwright install chromium`, et elle est sautée sans eux ; `NETWORK=1` ajoute les vrais appels aux sources. `ruff check .` et `ruff format --check .` (ruff 0.17.8, réglages dans `pyproject.toml`) doivent passer : la CI lance les deux, les tests sous Windows, macOS et Linux avec Python 3.10 et 3.13, et la page dans Chromium.

## Licence

Code sous licence MIT. Montaine Marteau, 2026.
