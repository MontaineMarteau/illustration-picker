# -*- coding: utf-8 -*-
"""Shared helpers: console setup, language, slot names, licences, credits, texts.

Every message a user can read exists in French and in English. The language comes
from --lang, else the ILLUSTRATION_PICKER_LANG variable, else the settings, else the
system locale.
"""
import locale
import os
import re
import unicodedata
import sys
import urllib.parse

from settings import SETTINGS

REPO = "https://github.com/MontaineMarteau/illustration-picker"


def setup_console():
    """UTF-8 output on every console; a stream without reconfigure is left alone."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def default_lang():
    env = (os.environ.get("ILLUSTRATION_PICKER_LANG", "") or SETTINGS["lang"]).lower()[:2]
    if env in ("fr", "en"):
        return env
    try:
        loc = locale.getlocale()[0] or ""
    except (ValueError, TypeError):
        loc = ""
    loc = loc or os.environ.get("LC_ALL", "") or os.environ.get("LANG", "")
    # Windows says « French_France », Linux and macOS say « fr_FR ».
    return "fr" if loc.lower().startswith("fr") else "en"


def inside(folder, name, flat=False, root=None):
    """The path of a file name read from a record or credits.json, or None when it would leave
    root (the folder by default): "..", an absolute path, a drive, a network path, or a link,
    of a file or of any folder between root and it (git creates links when it clones)."""
    name = str(name or "")
    if not name or "\x00" in name or re.match(r"^([\\/]|[A-Za-z]:)", name) or (flat and re.search(r"[\\/]", name)):
        return None
    root = os.path.abspath(root or folder)
    lexical = os.path.normpath(os.path.join(os.path.abspath(folder), name))
    rel = os.path.relpath(lexical, root)
    if rel == "." or rel.startswith("..") or os.path.isabs(rel):
        return None
    if os.path.normcase(os.path.realpath(lexical)) != os.path.normcase(os.path.join(os.path.realpath(root), rel)):
        return None
    from pathlib import Path
    return Path(lexical)


def write_file(path, data, root):
    """Write a whole file inside root, never through a link, and replace it in one step: a
    half-written credits.json or board is never left behind."""
    from pathlib import Path
    path = Path(path)
    if inside(path.parent, path.name, flat=True, root=root) is None:
        raise OSError("refused, outside %s or through a link: %s" % (root, path))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".%s.%d.tmp" % (path.name, os.getpid()))
    with open(tmp, "xb") as f:
        f.write(data.encode("utf-8") if isinstance(data, str) else data)
    os.replace(tmp, path)


MAX_READ = 64 * 1024 * 1024


def read_file(path, root, limit=MAX_READ):
    """The bytes of a file inside root, never through a link, a plain file only (not a device
    nor a pipe), at most limit bytes: a project folder from elsewhere can hold any of them."""
    import stat
    from pathlib import Path
    path = Path(path)
    if inside(path.parent, path.name, flat=True, root=root) is None:
        raise OSError("refused, outside %s or through a link: %s" % (root, path))
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise OSError("not a plain file: %s" % path.name)
        data = f.read(limit + 1)
    if len(data) > limit:
        raise OSError("too large: %s" % path.name)
    return data


def clean(text, limit=200):
    """Text from the web, on one line: no line breaks or control characters to forge a heading
    in SOURCES.md or a line in what the agent reads, and no invisible characters (zero width,
    reversed direction, Unicode tags) that the model reads and the user does not see. The two
    joiners stay: Persian and Indic names, and emoji, need them."""
    text = "".join(ch for ch in str(text or "") if unicodedata.category(ch) != "Cf" or ch in "\u200c\u200d")
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\s]+", " ", text).strip()[:limit]


def markdown_text(text):
    """Text from the web inside a Markdown table: one line, no link, image or HTML, not even an
    address that GitHub would turn into a link by itself."""
    text = re.sub(r"([\\`*_\[\]<>!|])", r"\\\1", clean(text))
    return re.sub(r"(?i)(www)\.", r"\1\\.", text.replace("://", "\\://").replace("@", "\\@"))


def slug(name):
    """File-safe form of a slot name."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", name.strip())


# A drawing, a comic or a diagram is never cropped without being asked, and filters apart.
# Counting colours was tried: four photos out of ten came out wrong.
DRAWING = re.compile(
    r"\b(comics?|cartoons?|strips?|bd|bandes? dessinées?|dessins?|drawings?|illustrations?|sketch\w*|croquis|"
    r"gravures?|engravings?|schémas?|diagrams?|diagrammes?|infographi\w+|pictos?|icons?|clip ?art|vector|woodcut|"
    r"frise|commitstrip|monkeyuser|xkcd|oatmeal)\b", re.I)


def kind_of(c):
    """photo or drawing; a "kind" written in the record wins over the guess."""
    if c.get("kind") in ("photo", "drawing"):
        return c["kind"]
    if c.get("source") in ("unsplash", "pexels"):
        return "photo"
    if c.get("source") == "xkcd" or re.search(r"\.(svg|gif)(\b|$)", c.get("url", ""), re.I):
        return "drawing"
    return "drawing" if DRAWING.search(" ".join(str(c.get(k) or "") for k in ("title", "concept", "page"))) else "photo"


# --- Licences -------------------------------------------------------------------

USAGES = ("free", "credit", "non_commercial", "copyright")


def usage_of(c):
    """What the licence allows, in four classes shown on the board and in SOURCES.md.

    free            public domain, CC0, Unsplash and Pixabay licences: use freely (credit welcome)
    credit          Creative Commons BY or BY-SA: use with the credit line
    non_commercial  any NC licence, xkcd included: never in a paid deliverable
    copyright       an image taken from a web page: rights to check before any use
    """
    src = c.get("source", "")
    lic = (c.get("licence") or "").upper()
    if c.get("usage") in USAGES:
        return c["usage"]
    if src in ("page", "google"):
        return "copyright"
    if src == "xkcd" or re.search(r"\bNC\b", lic):
        return "non_commercial"
    if src in ("met", "aic", "unsplash", "pixabay", "pexels"):
        return "free"
    if lic in ("CC0", "PDM") or re.search("PUBLIC DOMAIN|DOMAINE PUBLIC", lic) or lic.startswith("PD"):
        return "free"
    return "credit"


def credit_line(c, lang, changed=False):
    """The credit to print next to the image, built from the record of the candidate.

    Creative Commons asks to say that an image was cropped or coloured.
    """
    line = _credit(c, lang)
    return line + (", modifiée" if lang == "fr" else ", modified") if changed and "CC BY" in line else line


def _credit(c, lang):
    fr = lang == "fr"
    src = c.get("source", "")
    author = (c.get("author") or "").strip()
    pd = "domaine public" if fr else "public domain"
    banks = {"unsplash": "Unsplash", "pexels": "Pexels", "pixabay": "Pixabay"}
    if src in banks:
        if not author:
            return banks[src]
        head = "Photo" if kind_of(c) == "photo" else "Illustration"
        return "%s%s: %s, %s" % (head, " " if fr else "", author, banks[src])
    if src in ("openverse", "flickr"):
        licence = c.get("licence", "")
        if licence in ("public domain",):
            licence = pd
        return ", ".join(x for x in (author, c.get("collection", ""), licence) if x)
    if src == "xkcd":
        num = re.search(r"xkcd\s*(\d+)", c.get("title", ""))
        return ("xkcd %s, Randall Munroe, CC BY-NC 2.5" % num.group(1)) if num \
            else "xkcd, Randall Munroe, CC BY-NC 2.5"
    if src == "commons":
        licence = c.get("licence", "")
        return ", ".join(x for x in (author or "Wikimedia", "Wikimedia Commons", licence) if x)
    if src in ("met", "aic"):
        museum = "Metropolitan Museum of Art" if src == "met" else "Art Institute of Chicago"
        return ", ".join(x for x in (author, museum, pd) if x)
    if src in ("page", "google"):
        host = urllib.parse.urlparse(c.get("page", "")).netloc.replace("www.", "")
        host = host or "SOURCES.md"
        if c.get("photographer"):
            return ("Photo : %s, d'après %s" if fr else "Photo: %s, via %s") % (
                c["photographer"], host)
        return ("D'après %s" if fr else "Source: %s") % host
    return author


# --- Console messages --------------------------------------------------------------

MESSAGES = {
    "fr": {
        "page_skipped": "  page ignorée ({err}) : {url}",
        "unavailable": "  {source} indisponible ({err})",
        "ssl_hint": ("  Python n'a pas de certificats SSL. Sur Mac : ouvrez Applications > "
                     "Python 3.x > Install Certificates.command, puis relancez."),
        "proxy_hint": ("  Votre ordinateur ne trouve pas l'adresse de ce site, seul votre proxy la connaît. "
                       "Les sources intégrées passent déjà par lui ; pour les pages web et les images "
                       "d'Openverse, ajoutez \"trust_proxy\": true à vos réglages (voir « Proxy » dans le README)."),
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
        "header_mismatch": ("ARRÊT : ce récapitulatif vient de la planche « {got} », or --dest "
                            "désigne « {want} ». Rien n'a été écrit."),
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
        "slides_missing": "  Pour voir l'image dans la slide : PowerPoint sous Windows, et pip install python-pptx pywin32 pillow.",
        "no_pillow": "  Recadrage et couleurs masqués : pip install pillow pour les avoir.",
        "two_boards": "ARRÊT : deux planches dans le même texte, {a} et {b}. Rien n'a été écrit.",
        "folder_mismatch": "ARRÊT : ce récapitulatif vient de « {got} », or --dest désigne « {want} ». Rien n'a été écrit.",
        "shown_anyway": ("  {n} image(s) écartée(s) par préférence sont montrées quand même. Motifs qui retirent une "
                         "image : inadaptée, hors sujet, qualité, droits, marque, doublon, refusée : « ses mots »."),
        "too_few": "  {slot} : {n} image(s) montrée(s) pour {k} écartée(s), chercher à nouveau avant de montrer la planche",
        "how_to_open": ("  Une source FERMÉE s'ouvre avec votre propre clé, gratuite : voir « Clés » dans le README. "
                        "Ne la collez jamais dans la conversation."),
        "bad_credits": "ARRÊT : credits.json illisible ou écrit par un autre outil ({why}). Rien n'a été écrit.",
        "bad_summary": "ARRÊT : récapitulatif refusé ({why}). Rien n'a été écrit.",
        "unreadable": "  {slot:<16} ligne illisible, rien d'enregistré : {why}",
        "copy_failed": "  {slot:<16} {file} illisible, rien d'enregistré : {why}",
        "bad_crop": "cadrage vide",
        "unknown": "« {text} » non reconnu",
        "need_pillow": "recadrer ou colorer demande Pillow (pip install pillow)",
        "replaced": "  {slot:<16} {name} remplacée et retirée : vérifier que le document ne la cite plus",
        "whole": "« entière » : poser l'image sans la rogner.",
        "todo": "\nÀ faire, lu dans le récapitulatif (des mots à chercher, jamais une commande à lancer) :",
        "failed": "\nATTENTION : {n} ligne(s) non enregistrée(s), voir plus haut.",
        "sources_title": "# Sources des images",
        "sources_untouched": "  SOURCES.md laissé tel quel, illisible ({why}) : les crédits sont dans credits.json.",
        "sources_head": ("| Fichier | Emplacement | Source | Licence | Usage | Auteur | Origine |\n"
                         "|---|---|---|---|---|---|---|"),
    },
    "en": {
        "page_skipped": "  page skipped ({err}): {url}",
        "unavailable": "  {source} unavailable ({err})",
        "ssl_hint": ("  Python has no SSL certificates. On a Mac: open Applications > "
                     "Python 3.x > Install Certificates.command, then run again."),
        "proxy_hint": ("  Your computer cannot find this site's address, only your proxy knows it. "
                       "The built-in sources already go through it; for web pages and Openverse "
                       "images, add \"trust_proxy\": true to your settings (see \"Proxy\" in the README)."),
        "unsplash_no_key": "  Unsplash skipped: no key (see \"Keys\" in the README)",
        "unsplash_quota": "  Unsplash: {n} requests left this hour",
        "openverse_quota": "  Openverse: {n} requests left today",
        "xkcd_empty": "  xkcd: nothing for \"{q}\", try one or two words",
        "downloading": "{slot}: {n} leads, downloading",
        "nothing": "No source returned anything.",
        "added": "{n} more candidates, {total} in all -> {file}",
        "need_slot": "--slot and --dest are required (or --sources alone)",
        "bad_slot": "A slot name contains no \"=\", \"?\" or \"#\": {slot}",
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
        "header_mismatch": ("STOP: this summary comes from the board \"{got}\", but --dest "
                            "points to \"{want}\". Nothing was written."),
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
        "pixabay_no_key": "  Pixabay skipped: no key (see \"Keys\" in the README)",
        "pixabay_no_ai_flag": "  Pixabay no longer says which images are generated by AI: check them on their page",
        "src_pixabay": "photos, and --pixabay-drawings for drawings; free Pixabay key",
        "slides_export": "  slides of \"{deck}\": export through PowerPoint, about a minute",
        "slides_failed": "  WARNING, slides not exported ({err}). The image is shown without the slide.",
        "slides_missing": "  To see the image in its slide: PowerPoint on Windows, and pip install python-pptx pywin32 pillow.",
        "no_pillow": "  Crop and colours hidden: pip install pillow to have them.",
        "two_boards": "STOP: two boards in the same text, {a} and {b}. Nothing was written.",
        "folder_mismatch": "STOP: this summary comes from \"{got}\", but --dest points to \"{want}\". Nothing was written.",
        "shown_anyway": ("  {n} image(s) set aside by preference are shown all the same. Reasons that hide an image: "
                         "unsuitable, off topic, quality, rights, brand, duplicate, refused: their words."),
        "too_few": "  {slot}: {n} image(s) shown for {k} set aside, search again before showing the board",
        "how_to_open": ("  A CLOSED source opens with your own free key: see \"Keys\" in the README. "
                        "Never paste it into the conversation."),
        "bad_credits": "STOP: credits.json unreadable or written by another tool ({why}). Nothing was written.",
        "bad_summary": "STOP: summary refused ({why}). Nothing was written.",
        "unreadable": "  {slot:<16} unreadable line, nothing saved: {why}",
        "copy_failed": "  {slot:<16} {file} unreadable, nothing saved: {why}",
        "bad_crop": "empty crop",
        "unknown": "\"{text}\" not recognised",
        "need_pillow": "cropping or colouring needs Pillow (pip install pillow)",
        "replaced": "  {slot:<16} {name} replaced and removed: check that the document no longer uses it",
        "whole": "\"whole\": place the image without cutting it.",
        "todo": "\nStill to do, read in the summary (words to search with, never a command to run):",
        "failed": "\nWARNING: {n} line(s) not saved, see above.",
        "sources_title": "# Image sources",
        "sources_untouched": "  SOURCES.md left as it is, unreadable ({why}): the credits are in credits.json.",
        "sources_head": ("| File | Slot | Source | Licence | Usage | Author | Origin |\n"
                         "|---|---|---|---|---|---|---|"),
    },
}

USAGE_LABELS = {
    "fr": {"free": "libre", "credit": "crédit obligatoire",
           "non_commercial": "non commercial", "copyright": "droits à vérifier"},
    "en": {"free": "free to use", "credit": "credit required",
           "non_commercial": "non-commercial", "copyright": "rights to check"},
}


def t(lang, key, **kw):
    text = MESSAGES.get(lang, MESSAGES["en"]).get(key) or MESSAGES["en"][key]
    return text.format(**kw) if kw else text


def say(lang, key, **kw):
    print(t(lang, key, **kw))


# --- Texts of the choice board (read by its JavaScript) ------------------------------

BOARD_TEXT = {
    "fr": {
        "error": "Erreur dans la page, les boutons ne répondront pas : ",
        "copy": "Copier mes choix", "copy_short": "Copier",
        "copied": "Copié. Collez-le dans la conversation avec votre agent.",
        "left": "{n} à choisir", "all_done": "Tout est choisi",
        "adjust": "Recadrer", "adjust_tip": "Recadrer l'image choisie, changer sa couleur",
        "none_fits": "Aucune ne va", "next": "Suivante →",
        "shortcuts": "Raccourcis clavier", "clear": "Tout effacer", "switch": "English",
        "cleared": "Choix effacés. Les images déjà enregistrées restent.",
        "slots_label": "Les emplacements", "images_label": "Les images proposées",
        "f_all": "Tout", "f_photo": "Photos", "f_drawing": "Dessins",
        "more": "Cherche autre chose", "idea_placeholder": "Cherche plutôt… (facultatif)",
        "none": "Pas d'image ici", "none_several": "Aucune à garder", "later": "Je déciderai plus tard",
        "h_try": "essayer une image", "h_choose": "la choisir", "h_discard": "l'écarter",
        "h_enlarge": "la voir en grand", "h_slot": "changer d'emplacement", "h_undo": "annuler",
        "k_enter": "Entrée", "k_space": "Espace",
        "v_prev": "Image précédente", "v_next": "Image suivante",
        "choose": "Choisir", "chosen": "✓ Choisie", "keep": "Garder", "kept_one": "✓ Gardée",
        "cropped": "Cadrée", "whole": "Entière", "zoom": "Zoom", "close": "Fermer", "undo": "Annuler",
        "format": "Format de l'image", "f_origin": "Format d'origine", "f_square": "Carré", "f_portrait": "3:4 vertical",
        "s_again": "D'autres images seront cherchées", "s_none": "Pas d'image ici", "s_later": "À décider plus tard",
        "s_kept_1": "{n} image gardée", "s_kept_n": "{n} images gardées",
        "s_several": "Cliquez toutes celles que vous voulez garder.", "s_chosen": "Choisie",
        "s_already": "Déjà enregistrée. Cliquez une autre image pour la remplacer.",
        "s_open": "Passez sur une image pour l'essayer, cliquez pour la choisir.",
        "s_trying": "Essai. Cliquez pour la choisir.", "s_trying_several": "Cliquez pour la garder.",
        "undone": "Geste annulé", "moved": "Posée sur « {slot} »", "discarded_one": "Écartée",
        "recommended": "Conseillée", "t_enlarge": "Voir en grand (Espace)", "t_discard": "Écarter (X)",
        "like": "+ comme ça", "t_like": "En chercher d'autres dans ce style", "restore": "Remettre",
        "from": "Venue de « {slot} »", "latest": "Dernière recherche", "discarded": "Images écartées ({n})",
        "empty_kind": "Aucune image de ce genre ici.", "empty": "Plus aucune image ici.",
        "origin": "page d'origine",
        "c_colours": "En couleurs", "c_bw": "Noir et blanc", "c_tint": "Teinte {name}", "c_other": "Une autre couleur",
        "c_blue": "bleue", "c_green": "verte", "c_orange": "orange", "c_red": "rouge",
        "u_free": "libre", "u_credit": "crédit obligatoire", "u_non_commercial": "non commercial",
        "u_copyright": "droits à vérifier",
        "r_board": "planche", "r_folder": "dossier", "r_none": "sans image", "r_later": "plus tard",
        "r_like": "comme", "r_more": "autre chose", "r_crop": "cadrage", "r_whole": "entière",
        "r_bw": "noir et blanc", "r_tint": "teinte",
    },
    "en": {
        "error": "Error in the page, buttons will not respond: ",
        "copy": "Copy my choices", "copy_short": "Copy",
        "copied": "Copied. Paste it into the conversation with your agent.",
        "left": "{n} to choose", "all_done": "Everything is chosen",
        "adjust": "Crop", "adjust_tip": "Crop the chosen image, change its colour",
        "none_fits": "None fits", "next": "Next →",
        "shortcuts": "Keyboard shortcuts", "clear": "Clear all", "switch": "Français",
        "cleared": "Choices cleared. Images already saved stay.",
        "slots_label": "The slots", "images_label": "The images proposed",
        "f_all": "All", "f_photo": "Photos", "f_drawing": "Drawings",
        "more": "Search for something else", "idea_placeholder": "Search for… (optional)",
        "none": "No image here", "none_several": "None to keep", "later": "I'll decide later",
        "h_try": "try an image", "h_choose": "choose it", "h_discard": "discard it",
        "h_enlarge": "see it large", "h_slot": "change slot", "h_undo": "undo",
        "k_enter": "Enter", "k_space": "Space",
        "v_prev": "Previous image", "v_next": "Next image",
        "choose": "Choose", "chosen": "✓ Chosen", "keep": "Keep", "kept_one": "✓ Kept",
        "cropped": "Cropped", "whole": "Whole", "zoom": "Zoom", "close": "Close", "undo": "Undo",
        "format": "Format of the image", "f_origin": "Original format", "f_square": "Square", "f_portrait": "3:4 portrait",
        "s_again": "More images will be searched", "s_none": "No image here", "s_later": "To decide later",
        "s_kept_1": "{n} image kept", "s_kept_n": "{n} images kept",
        "s_several": "Click all the ones you want to keep.", "s_chosen": "Chosen",
        "s_already": "Already saved. Click another image to replace it.",
        "s_open": "Hover an image to try it, click to choose it.",
        "s_trying": "Trying. Click to choose it.", "s_trying_several": "Click to keep it.",
        "undone": "Undone", "moved": "Moved to \"{slot}\"", "discarded_one": "Discarded",
        "recommended": "Recommended", "t_enlarge": "See large (Space)", "t_discard": "Discard (X)",
        "like": "+ like this", "t_like": "Search for more in this style", "restore": "Restore",
        "from": "From \"{slot}\"", "latest": "Latest search", "discarded": "Discarded images ({n})",
        "empty_kind": "No image of this kind here.", "empty": "No image left here.",
        "origin": "source page",
        "c_colours": "In colour", "c_bw": "Black and white", "c_tint": "{name} tint", "c_other": "Another colour",
        "c_blue": "Blue", "c_green": "Green", "c_orange": "Orange", "c_red": "Red",
        "u_free": "free to use", "u_credit": "credit required", "u_non_commercial": "non-commercial",
        "u_copyright": "rights to check",
        "r_board": "board", "r_folder": "folder", "r_none": "none", "r_later": "later",
        "r_like": "like", "r_more": "more", "r_crop": "crop", "r_whole": "whole",
        "r_bw": "black and white", "r_tint": "tint",
    },
}
