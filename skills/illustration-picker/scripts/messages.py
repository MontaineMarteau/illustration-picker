"""What a person reads: the messages of the scripts and the words of the board, in French and
in English, and the language they are written in.

The language comes from --lang, else the ILLUSTRATION_PICKER_LANG variable, else the
settings, else the system locale. A program that wraps the scripts names its own options
with the setting "options": every "--option" of a message is replaced by its name there.
"""

from __future__ import annotations

import locale
import os
import re
import socket
import sys
import urllib.error

import settings

MESSAGES = {
    "fr": {
        "page_skipped": "  page ignorée ({err}) : {url}",
        "unavailable": "  {source} indisponible ({err})",
        "ssl_hint": (
            "  Python n'a pas de certificats SSL. Sur Mac : ouvrez Applications > "
            "Python 3.x > Install Certificates.command, puis relancez."
        ),
        "proxy_hint": (
            "  Votre ordinateur ne trouve pas l'adresse de ce site, seul votre proxy la connaît. "
            "Les sources intégrées passent déjà par lui ; pour les pages web et les images "
            'd\'Openverse, ajoutez "trust_proxy": true à vos réglages (voir « Proxy » dans le README).'
        ),
        "unsplash_no_key": "  Unsplash sauté : pas de clé (voir « Clés » dans le README)",
        "unsplash_quota": "  Unsplash : {n} requêtes restantes sur l'heure",
        "openverse_quota": "  Openverse : {n} requêtes restantes aujourd'hui",
        "xkcd_empty": "  xkcd : rien pour « {q} », essayez un ou deux mots",
        "downloading": "{slot} : {n} pistes, téléchargement",
        "nothing": "Aucune source n'a rien rendu.",
        "added": "{n} candidats de plus, {total} en tout -> {file}",
        "need_slot": "--slot et --dest sont requis (ou --sources seul)",
        "bad_slot": "Un nom d'emplacement ne contient ni « = » ni « ? » ni « # » : {slot}",
        "open": "ouvert",
        "closed": "FERMÉ",
        "src_pages": "les images de pages web (trouvées par la recherche de l'agent) ; droits à vérifier",
        "src_commons": "Wikimedia Commons, schémas et photos, licence par fichier",
        "src_openverse": "Creative Commons de Flickr, iNaturalist, Wikimedia ; quota affiché à chaque recherche",
        "src_museums": "Met et Art Institute of Chicago, domaine public ; concepts intemporels",
        "src_xkcd": "dessins xkcd, un ou deux mots ; licence non commerciale",
        "src_unsplash": "photos ; clé gratuite Unsplash",
        "no_record": "Aucune fiche dans {path}",
        "board_written": "{slots} emplacement(s), {n} vignettes -> {file}",
        "board_opened": "Ouverte dans le navigateur. Sinon, ouvrez ce fichier : {file}",
        "header_mismatch": (
            "ARRÊT : ce récapitulatif vient de la planche « {got} », or --dest désigne « {want} ». Rien n'a été écrit."
        ),
        "no_recap": "Ni --choice ni récapitulatif : {file} est absent.",
        "no_record_for": "  {slot:<16} fiche introuvable",
        "taken_from": "  {slot:<16} {file} vient de {src}, repris de là",
        "ambiguous": "  {slot:<16} {file} existe dans {where} : préciser, par exemple {slot} = {first}/{file}",
        "missing": "  {slot:<16} candidat {file} absent de la fiche",
        "exists": "  {slot:<16} {name} existe déjà (--redo pour remplacer)",
        "kept": "  {slot:<16} {name:<26} {credit}",
        "warn_copyright": "    ATTENTION : image prise sur une page web, droits à vérifier avant toute diffusion",
        "warn_nc": "    ATTENTION : licence non commerciale, jamais dans un livrable vendu",
        "summary": "\n{n} image(s) retenue(s) dans {dest} ; credits.json et SOURCES.md à jour.",
        "nothing_kept": "Aucune image retenue.",
        "unsplash_reported": "  Unsplash prévenu pour {file} ({author})",
        "unsplash_report_failed": "  Unsplash non prévenu pour {file} ({err})",
        "pixabay_no_key": "  Pixabay sauté : pas de clé (voir « Clés » dans le README)",
        "pixabay_no_ai_flag": "  Pixabay ne dit plus quelles images sont générées par IA : les vérifier sur leur page",
        "src_pixabay": "photos, et --pixabay-drawings pour les dessins ; clé gratuite Pixabay",
        "slides_export": "  slides de « {deck} » : export par PowerPoint, une minute environ",
        "slides_failed": "  ATTENTION, slides non exportées ({err}). L'image s'affiche sans la slide.",
        "slides_missing": (
            "  Pour voir l'image dans la slide : PowerPoint sous Windows, et pip install -U python-pptx pywin32 pillow."
        ),
        "no_pillow": "  Recadrage et couleurs masqués : pip install -U pillow pour les avoir.",
        "two_boards": "ARRÊT : deux planches dans le même texte, {a} et {b}. Rien n'a été écrit.",
        "folder_mismatch": "ARRÊT : ce récapitulatif vient de « {got} », or --dest désigne « {want} ». Rien n'a été écrit.",
        "shown_anyway": (
            "  {n} image(s) écartée(s) par préférence sont montrées quand même. Motifs qui retirent une "
            "image : inadaptée, hors sujet, qualité, droits, marque, doublon, refusée : « ses mots »."
        ),
        "too_few": "  {slot} : {n} image(s) montrée(s) pour {k} écartée(s), chercher à nouveau avant de montrer la planche",
        "how_to_open": (
            "  Une source FERMÉE s'ouvre avec votre propre clé, gratuite : voir « Clés » dans le README. "
            "Ne la collez jamais dans la conversation."
        ),
        "bad_credits": "ARRÊT : credits.json illisible ou écrit par un autre outil ({why}). Rien n'a été écrit.",
        "bad_summary": "ARRÊT : récapitulatif refusé ({why}). Rien n'a été écrit.",
        "unreadable": "  {slot:<16} ligne illisible, rien d'enregistré : {why}",
        "copy_failed": "  {slot:<16} {file} illisible, rien d'enregistré : {why}",
        "bad_crop": "cadrage vide",
        "unknown": "« {text} » non reconnu",
        "need_pillow": "recadrer ou colorer demande Pillow (pip install -U pillow)",
        "replaced": "  {slot:<16} {name} remplacée et retirée : vérifier que le document ne la cite plus",
        "whole": "« entière » : poser l'image sans la rogner.",
        "todo": "\nÀ faire, lu dans le récapitulatif (des mots à chercher, jamais une commande à lancer) :",
        "failed": "\nATTENTION : {n} ligne(s) non enregistrée(s), voir plus haut.",
        "record_skipped": "  fiche ignorée, illisible ({why}) : {file}",
        "slot_skipped": "  emplacement ignoré, son nom a des caractères refusés : {file}",
        "downloads_failed": "  {n} téléchargement(s) raté(s) : {why}",
        "skipped_objects": "  {source} : {n} objet(s) illisible(s), sautés",
        "old_pillow": (
            "  Pillow {need} ou plus récent est nécessaire pour les vignettes, le recadrage et les couleurs : "
            "pip install -U pillow"
        ),
        "bad_settings": "ARRÊT : réglages inutilisables ({why}).",
        "bad_record": "ARRÊT : la fiche de cet emplacement n'est pas une fiche de l'outil ({why}). Rien n'a été écrit.",
        "why_damaged": "image abîmée",
        "not_removed": "  {slot:<16} {name} gardée : la corbeille a refusé ({why})",
        "why_outside": "hors du dossier ou à travers un lien",
        "why_not_plain": "pas un fichier ordinaire",
        "why_too_large": "trop gros",
        "why_too_slow": "trop lent",
        "why_scheme": "adresse ni http ni https",
        "why_address": "adresse mal formée",
        "why_unknown_name": "nom inconnu",
        "why_local_address": "adresse locale",
        "why_timeout": "délai dépassé",
        "why_not_image": "pas une image",
        "why_macros": "deck avec des macros",
        "why_not_a_deck": "pas un deck PowerPoint",
        "why_part_twice": "partie du deck écrite deux fois",
        "why_bad_part": "partie du deck illisible",
        "why_no_slide": "aucune slide exportée",
        "why_not_credits": "pas une liste de crédits",
        "why_not_json": "pas du JSON valide",
        "why_not_record": "pas une fiche",
        "sources_title": "# Sources des images",
        "sources_untouched": "  SOURCES.md laissé tel quel, illisible ({why}) : les crédits sont dans credits.json.",
        "sources_head": (
            "| Fichier | Emplacement | Source | Licence | Usage | Auteur | Origine |\n|---|---|---|---|---|---|---|"
        ),
    },
    "en": {
        "page_skipped": "  page skipped ({err}): {url}",
        "unavailable": "  {source} unavailable ({err})",
        "ssl_hint": (
            "  Python has no SSL certificates. On a Mac: open Applications > "
            "Python 3.x > Install Certificates.command, then run again."
        ),
        "proxy_hint": (
            "  Your computer cannot find this site's address, only your proxy knows it. "
            "The built-in sources already go through it; for web pages and Openverse "
            'images, add "trust_proxy": true to your settings (see "Proxy" in the README).'
        ),
        "unsplash_no_key": '  Unsplash skipped: no key (see "Keys" in the README)',
        "unsplash_quota": "  Unsplash: {n} requests left this hour",
        "openverse_quota": "  Openverse: {n} requests left today",
        "xkcd_empty": '  xkcd: nothing for "{q}", try one or two words',
        "downloading": "{slot}: {n} leads, downloading",
        "nothing": "No source returned anything.",
        "added": "{n} more candidates, {total} in all -> {file}",
        "need_slot": "--slot and --dest are required (or --sources alone)",
        "bad_slot": 'A slot name contains no "=", "?" or "#": {slot}',
        "open": "open",
        "closed": "CLOSED",
        "src_pages": "images from web pages (found by the agent's web search); rights to check",
        "src_commons": "Wikimedia Commons, diagrams and photos, licence per file",
        "src_openverse": "Creative Commons from Flickr, iNaturalist, Wikimedia; quota shown at each search",
        "src_museums": "Met and Art Institute of Chicago, public domain; timeless concepts",
        "src_xkcd": "xkcd cartoons, one or two words; non-commercial licence",
        "src_unsplash": "photos; free Unsplash key",
        "no_record": "No record in {path}",
        "board_written": "{slots} slot(s), {n} thumbnails -> {file}",
        "board_opened": "Opened in the browser. If not, open this file: {file}",
        "header_mismatch": (
            'STOP: this summary comes from the board "{got}", but --dest points to "{want}". Nothing was written.'
        ),
        "no_recap": "Neither --choice nor a summary: {file} is missing.",
        "no_record_for": "  {slot:<16} record not found",
        "taken_from": "  {slot:<16} {file} comes from {src}, taken from there",
        "ambiguous": "  {slot:<16} {file} exists in {where}: be specific, e.g. {slot} = {first}/{file}",
        "missing": "  {slot:<16} candidate {file} not in the record",
        "exists": "  {slot:<16} {name} already exists (--redo to replace)",
        "kept": "  {slot:<16} {name:<26} {credit}",
        "warn_copyright": "    WARNING: image taken from a web page, check the rights before sharing",
        "warn_nc": "    WARNING: non-commercial licence, never in a paid deliverable",
        "summary": "\n{n} image(s) kept in {dest}; credits.json and SOURCES.md updated.",
        "nothing_kept": "No image kept.",
        "unsplash_reported": "  Unsplash notified for {file} ({author})",
        "unsplash_report_failed": "  Unsplash not notified for {file} ({err})",
        "pixabay_no_key": '  Pixabay skipped: no key (see "Keys" in the README)',
        "pixabay_no_ai_flag": "  Pixabay no longer says which images are generated by AI: check them on their page",
        "src_pixabay": "photos, and --pixabay-drawings for drawings; free Pixabay key",
        "slides_export": '  slides of "{deck}": export through PowerPoint, about a minute',
        "slides_failed": "  WARNING, slides not exported ({err}). The image is shown without the slide.",
        "slides_missing": (
            "  To see the image in its slide: PowerPoint on Windows, and pip install -U python-pptx pywin32 pillow."
        ),
        "no_pillow": "  Crop and colours hidden: pip install -U pillow to have them.",
        "two_boards": "STOP: two boards in the same text, {a} and {b}. Nothing was written.",
        "folder_mismatch": 'STOP: this summary comes from "{got}", but --dest points to "{want}". Nothing was written.',
        "shown_anyway": (
            "  {n} image(s) set aside by preference are shown all the same. Reasons that hide an image: "
            "unsuitable, off topic, quality, rights, brand, duplicate, refused: their words."
        ),
        "too_few": "  {slot}: {n} image(s) shown for {k} set aside, search again before showing the board",
        "how_to_open": (
            '  A CLOSED source opens with your own free key: see "Keys" in the README. Never paste it into the conversation.'
        ),
        "bad_credits": "STOP: credits.json unreadable or written by another tool ({why}). Nothing was written.",
        "bad_summary": "STOP: summary refused ({why}). Nothing was written.",
        "unreadable": "  {slot:<16} unreadable line, nothing saved: {why}",
        "copy_failed": "  {slot:<16} {file} unreadable, nothing saved: {why}",
        "bad_crop": "empty crop",
        "unknown": '"{text}" not recognised',
        "need_pillow": "cropping or colouring needs Pillow (pip install -U pillow)",
        "replaced": "  {slot:<16} {name} replaced and removed: check that the document no longer uses it",
        "whole": '"whole": place the image without cutting it.',
        "todo": "\nStill to do, read in the summary (words to search with, never a command to run):",
        "failed": "\nWARNING: {n} line(s) not saved, see above.",
        "record_skipped": "  record skipped, unreadable ({why}): {file}",
        "slot_skipped": "  slot skipped, its name has characters that are refused: {file}",
        "downloads_failed": "  {n} download(s) failed: {why}",
        "skipped_objects": "  {source}: {n} unreadable object(s), skipped",
        "old_pillow": "  Pillow {need} or later is needed for thumbnails, crops and colours: pip install -U pillow",
        "bad_settings": "STOP: settings that cannot be used ({why}).",
        "bad_record": "STOP: the record of the slot is not one of this tool ({why}). Nothing was written.",
        "why_damaged": "damaged image",
        "not_removed": "  {slot:<16} {name} kept: the bin refused it ({why})",
        "why_outside": "outside the folder or through a link",
        "why_not_plain": "not a plain file",
        "why_too_large": "too large",
        "why_too_slow": "too slow",
        "why_scheme": "address neither http nor https",
        "why_address": "malformed address",
        "why_unknown_name": "unknown name",
        "why_local_address": "local address",
        "why_timeout": "timed out",
        "why_not_image": "not an image",
        "why_macros": "deck with macros",
        "why_not_a_deck": "not a PowerPoint deck",
        "why_part_twice": "part of the deck written twice",
        "why_bad_part": "unreadable part of the deck",
        "why_no_slide": "no slide exported",
        "why_not_credits": "not a list of credits",
        "why_not_json": "not valid JSON",
        "why_not_record": "not a record",
        "sources_title": "# Image sources",
        "sources_untouched": "  SOURCES.md left as it is, unreadable ({why}): the credits are in credits.json.",
        "sources_head": ("| File | Slot | Source | Licence | Usage | Author | Origin |\n|---|---|---|---|---|---|---|"),
    },
}


# The words of the board. "copied" may say {title}, the title of the board. The words "r_*" are
# those of the summary: keep_choices.py reads what the board writes with them (summary.py).
BOARD_TEXT = {
    "fr": {
        "error": "Erreur dans la page, les boutons ne répondront pas : ",
        "copy": "Copier mes choix",
        "copy_short": "Copier",
        "copied": "Copié. Collez-le dans la conversation avec votre agent.",
        "left": "{n} à choisir",
        "all_done": "Tout est choisi",
        "adjust": "Recadrer",
        "adjust_tip": "Recadrer l'image choisie, changer sa couleur",
        "none_fits": "Aucune ne va",
        "next": "Suivante →",
        "shortcuts": "Raccourcis clavier",
        "clear": "Tout effacer",
        "switch": "English",
        "cleared": "Choix effacés. Les images déjà enregistrées restent.",
        "zone_deck": "Votre présentation",
        "zone_page": "Votre page",
        "zone_document": "Votre document",
        "zone_images": "Images trouvées",
        "zone_count": "{n} pour « {slot} »",
        "slots_label": "Les emplacements",
        "images_label": "Les images proposées",
        "f_all": "Tout",
        "f_photo": "Photos",
        "f_drawing": "Dessins",
        "more": "Cherche autre chose",
        "idea_placeholder": "Cherche plutôt… (facultatif)",
        "none": "Pas d'image ici",
        "none_several": "Aucune à garder",
        "later": "Je déciderai plus tard",
        "h_try": "essayer une image",
        "h_choose": "la choisir",
        "h_discard": "l'écarter",
        "h_enlarge": "la voir en grand",
        "h_slot": "changer d'emplacement",
        "h_undo": "annuler",
        "k_enter": "Entrée",
        "k_space": "Espace",
        "v_prev": "Image précédente",
        "v_next": "Image suivante",
        "choose": "Choisir",
        "chosen": "✓ Choisie",
        "keep": "Garder",
        "kept_one": "✓ Gardée",
        "cropped": "Cadrée",
        "whole": "Entière",
        "zoom": "Zoom",
        "close": "Fermer",
        "undo": "Annuler",
        "format": "Format de l'image",
        "f_origin": "Format d'origine",
        "f_square": "Carré",
        "f_portrait": "3:4 vertical",
        "s_again": "D'autres images seront cherchées",
        "s_none": "Pas d'image ici",
        "s_later": "À décider plus tard",
        "s_kept_1": "{n} image gardée",
        "s_kept_n": "{n} images gardées",
        "s_several": "Cliquez toutes celles que vous voulez garder.",
        "s_chosen": "Choisie",
        "s_already": "Déjà enregistrée. Cliquez une autre image pour la remplacer.",
        "s_open": "Passez sur une image pour l'essayer, cliquez pour la choisir.",
        "s_trying": "Essai. Cliquez pour la choisir.",
        "s_trying_several": "Cliquez pour la garder.",
        "undone": "Geste annulé",
        "moved": "Posée sur « {slot} »",
        "discarded_one": "Écartée",
        "recommended": "Conseillée",
        "t_enlarge": "Voir en grand (Espace)",
        "t_discard": "Écarter (X)",
        "like": "+ comme ça",
        "t_like": "En chercher d'autres dans ce style",
        "restore": "Remettre",
        "from": "Venue de « {slot} »",
        "latest": "Dernière recherche",
        "discarded": "Images écartées ({n})",
        "empty_kind": "Aucune image de ce genre ici.",
        "empty": "Plus aucune image ici.",
        "origin": "page d'origine",
        "c_colours": "En couleurs",
        "c_bw": "Noir et blanc",
        "c_tint": "Teinte {name}",
        "c_other": "Une autre couleur",
        "c_blue": "bleue",
        "c_green": "verte",
        "c_orange": "orange",
        "c_red": "rouge",
        "u_free": "libre",
        "u_credit": "crédit obligatoire",
        "u_non_commercial": "non commercial",
        "u_copyright": "droits à vérifier",
        "r_board": "planche",
        "r_folder": "dossier",
        "r_none": "sans image",
        "r_later": "plus tard",
        "r_like": "comme",
        "r_more": "autre chose",
        "r_crop": "cadrage",
        "r_whole": "entière",
        "r_bw": "noir et blanc",
        "r_tint": "teinte",
    },
    "en": {
        "error": "Error in the page, buttons will not respond: ",
        "copy": "Copy my choices",
        "copy_short": "Copy",
        "copied": "Copied. Paste it into the conversation with your agent.",
        "left": "{n} to choose",
        "all_done": "Everything is chosen",
        "adjust": "Crop",
        "adjust_tip": "Crop the chosen image, change its colour",
        "none_fits": "None fits",
        "next": "Next →",
        "shortcuts": "Keyboard shortcuts",
        "clear": "Clear all",
        "switch": "Français",
        "cleared": "Choices cleared. Images already saved stay.",
        "zone_deck": "Your presentation",
        "zone_page": "Your page",
        "zone_document": "Your document",
        "zone_images": "Images found",
        "zone_count": "{n} for “{slot}”",
        "slots_label": "The slots",
        "images_label": "The images proposed",
        "f_all": "All",
        "f_photo": "Photos",
        "f_drawing": "Drawings",
        "more": "Search for something else",
        "idea_placeholder": "Search for… (optional)",
        "none": "No image here",
        "none_several": "None to keep",
        "later": "I'll decide later",
        "h_try": "try an image",
        "h_choose": "choose it",
        "h_discard": "discard it",
        "h_enlarge": "see it large",
        "h_slot": "change slot",
        "h_undo": "undo",
        "k_enter": "Enter",
        "k_space": "Space",
        "v_prev": "Previous image",
        "v_next": "Next image",
        "choose": "Choose",
        "chosen": "✓ Chosen",
        "keep": "Keep",
        "kept_one": "✓ Kept",
        "cropped": "Cropped",
        "whole": "Whole",
        "zoom": "Zoom",
        "close": "Close",
        "undo": "Undo",
        "format": "Format of the image",
        "f_origin": "Original format",
        "f_square": "Square",
        "f_portrait": "3:4 portrait",
        "s_again": "More images will be searched",
        "s_none": "No image here",
        "s_later": "To decide later",
        "s_kept_1": "{n} image kept",
        "s_kept_n": "{n} images kept",
        "s_several": "Click all the ones you want to keep.",
        "s_chosen": "Chosen",
        "s_already": "Already saved. Click another image to replace it.",
        "s_open": "Hover an image to try it, click to choose it.",
        "s_trying": "Trying. Click to choose it.",
        "s_trying_several": "Click to keep it.",
        "undone": "Undone",
        "moved": 'Moved to "{slot}"',
        "discarded_one": "Discarded",
        "recommended": "Recommended",
        "t_enlarge": "See large (Space)",
        "t_discard": "Discard (X)",
        "like": "+ like this",
        "t_like": "Search for more in this style",
        "restore": "Restore",
        "from": 'From "{slot}"',
        "latest": "Latest search",
        "discarded": "Discarded images ({n})",
        "empty_kind": "No image of this kind here.",
        "empty": "No image left here.",
        "origin": "source page",
        "c_colours": "In colour",
        "c_bw": "Black and white",
        "c_tint": "{name} tint",
        "c_other": "Another colour",
        "c_blue": "Blue",
        "c_green": "Green",
        "c_orange": "Orange",
        "c_red": "Red",
        "u_free": "free to use",
        "u_credit": "credit required",
        "u_non_commercial": "non-commercial",
        "u_copyright": "rights to check",
        "r_board": "board",
        "r_folder": "folder",
        "r_none": "none",
        "r_later": "later",
        "r_like": "like",
        "r_more": "more",
        "r_crop": "crop",
        "r_whole": "whole",
        "r_bw": "black and white",
        "r_tint": "tint",
    },
}


USAGE_LABELS = {
    "fr": {"free": "libre", "credit": "crédit obligatoire", "non_commercial": "non commercial", "copyright": "droits à vérifier"},
    "en": {
        "free": "free to use",
        "credit": "credit required",
        "non_commercial": "non-commercial",
        "copyright": "rights to check",
    },
}
SUMMARY_WORDS = ("r_board", "r_folder", "r_none", "r_later", "r_like", "r_more", "r_crop", "r_whole", "r_bw", "r_tint")


def setup_console() -> None:
    """UTF-8 output on every console; a stream without reconfigure is left alone."""
    for name in ("stdout", "stderr"):
        try:
            getattr(sys, name).reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def default_lang() -> str:
    env = (os.environ.get("ILLUSTRATION_PICKER_LANG", "") or settings.peek()["lang"]).lower()[:2]
    if env in ("fr", "en"):
        return env
    try:
        loc = locale.getlocale()[0] or ""
    except (ValueError, TypeError):
        loc = ""
    loc = loc or os.environ.get("LC_ALL", "") or os.environ.get("LANG", "")
    # Windows says « French_France », Linux and macOS say « fr_FR ».
    return "fr" if loc.lower().startswith("fr") else "en"


_lang: str | None = None


def lang() -> str:
    """The language of the messages of this process."""
    global _lang
    if _lang is None:
        _lang = default_lang()
    return _lang


def set_lang(value: str | None) -> None:
    """fr or en; None goes back to the default."""
    global _lang
    _lang = value


def option(name: str) -> str:
    """The name of an option, as the program that wraps the scripts calls it."""
    return settings.peek()["options"].get(name, name)


def t(key: str, **kw: object) -> str:
    text = MESSAGES.get(lang(), MESSAGES["en"]).get(key) or MESSAGES["en"][key]
    text = re.sub(r"(?<![\w-])--[a-z][a-z-]*", lambda m: option(m.group()), text)
    return text.format(**kw) if kw else text


def say(key: str, **kw: object) -> None:
    print(t(key, **kw))


def reason(e: BaseException) -> str:
    """Why something failed, short, in the language of the messages; never an address, since a
    key can travel in one."""
    if isinstance(e, urllib.error.HTTPError):
        return "HTTP %d" % e.code
    code = getattr(e, "code", None)
    if isinstance(code, str) and "why_" + code in MESSAGES["en"]:
        return t("why_" + code)
    if isinstance(e, (TimeoutError, socket.timeout)):
        return t("why_timeout")
    inner = getattr(e, "reason", None)
    if isinstance(inner, BaseException):
        return reason(inner)
    return type(e).__name__


def board_texts() -> dict[str, dict[str, str]]:
    """The words of the board in each language, with the setting "text" applied to the language
    of the settings, to both when it sets none. SettingsError for an unknown key, or for words
    of the summary that would mean two things."""
    s = settings.get()
    unknown = sorted(set(s["text"]) - set(BOARD_TEXT["en"]))
    if unknown:
        raise settings.SettingsError("text: unknown keys: %s" % ", ".join(unknown))
    out = {}
    for code, words in BOARD_TEXT.items():
        out[code] = dict(words, **(s["text"] if code == (s["lang"] or code) else {}))
    # The summary is read in both languages at once: a word may not mean two things in either.
    said = {k: {out[code][k].strip().lower() for code in out} for k in SUMMARY_WORDS}
    every = [w for ws in said.values() for w in ws]
    if any(not w or "\n" in w for w in every) or len(set(every)) != len(every):
        raise settings.SettingsError("text: the words r_* of the summary must be distinct, on one line, in both languages")
    return out
