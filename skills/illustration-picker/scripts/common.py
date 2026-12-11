# -*- coding: utf-8 -*-
"""Shared helpers: console setup, language, slot names, licences, credits, texts.

Every message a user can read exists in French and in English. The language comes
from --lang, else the ILLUSTRATION_PICKER_LANG variable, else the system locale.
"""
import locale
import os
import re
import sys
import urllib.parse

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
    env = os.environ.get("ILLUSTRATION_PICKER_LANG", "").lower()[:2]
    if env in ("fr", "en"):
        return env
    try:
        loc = locale.getlocale()[0] or ""
    except (ValueError, TypeError):
        loc = ""
    loc = loc or os.environ.get("LC_ALL", "") or os.environ.get("LANG", "")
    # Windows says « French_France », Linux and macOS say « fr_FR ».
    return "fr" if loc.lower().startswith("fr") else "en"


def slug(name):
    """File-safe form of a slot name."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", name.strip())


def board_id(dest):
    """Identifier written at the top of the board summary, checked before saving."""
    from pathlib import Path
    return slug(Path(dest).resolve().name) or "illustrations"


# --- Licences -------------------------------------------------------------------

USAGES = ("free", "credit", "non_commercial", "copyright")


def usage_of(c):
    """What the licence allows, in four classes shown on the board and in SOURCES.md.

    free            public domain, CC0, Unsplash License: use freely (credit welcome)
    credit          Creative Commons BY or BY-SA: use with the credit line
    non_commercial  any NC licence, xkcd included: never in a paid deliverable
    copyright       an image taken from a web page: rights to check before any use
    """
    src = c.get("source", "")
    lic = (c.get("licence") or "").upper()
    if src == "page":
        return "copyright"
    if src == "xkcd" or re.search(r"\bNC\b", lic):
        return "non_commercial"
    if src in ("met", "aic", "unsplash"):
        return "free"
    if lic in ("CC0", "PDM") or "PUBLIC DOMAIN" in lic or lic.startswith("PD"):
        return "free"
    return "credit"


def credit_line(c, lang):
    """The credit to print next to the image, built from the record of the candidate."""
    fr = lang == "fr"
    src = c.get("source", "")
    author = (c.get("author") or "").strip()
    pd = "domaine public" if fr else "public domain"
    if src == "unsplash":
        if not author:
            return "Unsplash"
        return ("Photo : %s, Unsplash" if fr else "Photo: %s, Unsplash") % author
    if src == "openverse":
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
    if src == "page":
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
        "unsplash_no_key": "  Unsplash sauté : pas de variable UNSPLASH_ACCESS_KEY",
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
        "src_unsplash": "photos ; variable d'environnement UNSPLASH_ACCESS_KEY",
        "no_record": "Aucune fiche dans {path}",
        "board_written": "{slots} emplacement(s), {n} vignettes -> {file}",
        "board_opened": "Ouverte dans le navigateur. Sinon, ouvrez ce fichier : {file}",
        "board_js_broken": "ATTENTION, le JavaScript de la planche est cassé :",
        "header_unreadable": "En-tête du récapitulatif illisible : {line}",
        "header_mismatch": ("ARRÊT : ce récapitulatif vient de la planche « {got} », or --dest "
                            "désigne « {want} ». Rien n'a été écrit."),
        "no_recap": "Ni --choice ni récapitulatif : {file} est absent.",
        "not_a_pair": "  ignoré (ni « EMPLACEMENT = fichier » ni « EMPLACEMENT ? ... ») : {line}",
        "no_record_for": "  {slot:<16} fiche introuvable",
        "taken_from": "  {slot:<16} {file} vient de {src}, repris de là",
        "ambiguous": "  {slot:<16} {file} existe dans {where} : préciser, par exemple {slot} = {first}/{file}",
        "missing": "  {slot:<16} candidat {file} absent de la fiche",
        "exists": "  {slot:<16} {name} existe déjà (--redo pour remplacer)",
        "kept": "  {slot:<16} {name:<26} {credit}",
        "warn_copyright": "    ATTENTION : image prise sur une page web, droits à vérifier avant toute diffusion",
        "warn_nc": "    ATTENTION : licence non commerciale, jamais dans un livrable vendu",
        "none": "  {slot:<16} sans image",
        "later": "  {slot:<16} décision plus tard",
        "more": "  {slot:<16} à relancer, avec d'autres mots et d'autres sources",
        "idea": "  {slot:<16} à relancer sur cette idée : {idea}",
        "summary": "\n{n} image(s) retenue(s) dans {dest} ; credits.json et SOURCES.md à jour.",
        "nothing_kept": "Aucune image retenue.",
        "unsplash_reported": "  Unsplash prévenu pour {file} ({author})",
        "unsplash_report_failed": "  Unsplash non prévenu pour {file} ({err})",
        "sources_title": "# Sources des images",
        "sources_head": ("| Fichier | Emplacement | Source | Licence | Usage | Auteur | Origine |\n"
                         "|---|---|---|---|---|---|---|"),
    },
    "en": {
        "page_skipped": "  page skipped ({err}): {url}",
        "unavailable": "  {source} unavailable ({err})",
        "ssl_hint": ("  Python has no SSL certificates. On a Mac: open Applications > "
                     "Python 3.x > Install Certificates.command, then run again."),
        "unsplash_no_key": "  Unsplash skipped: no UNSPLASH_ACCESS_KEY variable",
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
        "src_unsplash": "photos; UNSPLASH_ACCESS_KEY environment variable",
        "no_record": "No record in {path}",
        "board_written": "{slots} slot(s), {n} thumbnails -> {file}",
        "board_opened": "Opened in the browser. If not, open this file: {file}",
        "board_js_broken": "WARNING, the board's JavaScript is broken:",
        "header_unreadable": "Unreadable summary header: {line}",
        "header_mismatch": ("STOP: this summary comes from the board \"{got}\", but --dest "
                            "points to \"{want}\". Nothing was written."),
        "no_recap": "Neither --choice nor a summary: {file} is missing.",
        "not_a_pair": "  skipped (neither \"SLOT = file\" nor \"SLOT ? ...\"): {line}",
        "no_record_for": "  {slot:<16} record not found",
        "taken_from": "  {slot:<16} {file} comes from {src}, taken from there",
        "ambiguous": "  {slot:<16} {file} exists in {where}: be specific, e.g. {slot} = {first}/{file}",
        "missing": "  {slot:<16} candidate {file} not in the record",
        "exists": "  {slot:<16} {name} already exists (--redo to replace)",
        "kept": "  {slot:<16} {name:<26} {credit}",
        "warn_copyright": "    WARNING: image taken from a web page, check the rights before sharing",
        "warn_nc": "    WARNING: non-commercial licence, never in a paid deliverable",
        "none": "  {slot:<16} no image",
        "later": "  {slot:<16} decide later",
        "more": "  {slot:<16} search again, with other words and other sources",
        "idea": "  {slot:<16} search again for this idea: {idea}",
        "summary": "\n{n} image(s) kept in {dest}; credits.json and SOURCES.md updated.",
        "nothing_kept": "No image kept.",
        "unsplash_reported": "  Unsplash notified for {file} ({author})",
        "unsplash_report_failed": "  Unsplash not notified for {file} ({err})",
        "sources_title": "# Image sources",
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
        "title_suffix": "choix des illustrations",
        "intro": ("Cliquez une vignette pour l'agrandir (flèches pour passer à la suivante, "
                  "Entrée pour la garder, Échap pour fermer). « Garder » choisit l'image, un "
                  "second clic annule. Le récapitulatif se remplit en bas : copiez-le dans la "
                  "conversation avec votre agent. Rien n'est supprimé, les images écartées "
                  "restent dans _candidates/."),
        "filter": "Ne montrer que ce qui reste à choisir",
        "tidy": "Ranger ce qui est choisi",
        "left": "({n} à traiter)",
        "none_left": "(rien à traiter)",
        "all_done": "Tout est choisi. Décochez la case ci-dessus pour tout revoir.",
        "candidates": "{n} candidats, {c} concept(s)",
        "keep": "Garder",
        "keep_this": "Garder celle-ci",
        "keep_for": "Garder pour cet emplacement",
        "close": "Fermer",
        "copy": "Copier le récapitulatif",
        "copied": "Copié",
        "clear": "Tout effacer",
        "more": "Cherche autre chose",
        "idea_label": "Cherche sur cette idée",
        "idea_placeholder": "ex. un sablier qui se vide",
        "none": "Pas besoin d'image",
        "later": "Je décide plus tard",
        "recommended": "conseillé",
        "already": "déjà retenue",
        "enlarge": "agrandir",
        "origin": "page d'origine",
        "count": "{n} emplacement(s) tranché(s) sur {total}",
        "error": "Erreur dans la page, les boutons ne répondront pas : ",
        "switch": "English",
        "u_free": "libre",
        "u_credit": "crédit obligatoire",
        "u_non_commercial": "non commercial",
        "u_copyright": "droits à vérifier",
    },
    "en": {
        "title_suffix": "choosing illustrations",
        "intro": ("Click a thumbnail to enlarge it (arrows for the next one, Enter to keep "
                  "it, Escape to close). \"Keep\" chooses the image, a second click undoes it. "
                  "The summary fills in at the bottom: copy it into the conversation with your "
                  "agent. Nothing is deleted, images you leave stay in _candidates/."),
        "filter": "Show only what is left to choose",
        "tidy": "Put away what is decided",
        "left": "({n} left)",
        "none_left": "(nothing left)",
        "all_done": "Everything is decided. Untick the box above to see it all again.",
        "candidates": "{n} candidates, {c} concept(s)",
        "keep": "Keep",
        "keep_this": "Keep this one",
        "keep_for": "Keep for this slot",
        "close": "Close",
        "copy": "Copy the summary",
        "copied": "Copied",
        "clear": "Clear all",
        "more": "Search for something else",
        "idea_label": "Search for this idea",
        "idea_placeholder": "e.g. an hourglass running out",
        "none": "No image needed",
        "later": "I'll decide later",
        "recommended": "recommended",
        "already": "already kept",
        "enlarge": "enlarge",
        "origin": "source page",
        "count": "{n} of {total} slot(s) decided",
        "error": "Error in the page, buttons will not respond: ",
        "switch": "Français",
        "u_free": "free to use",
        "u_credit": "credit required",
        "u_non_commercial": "non-commercial",
        "u_copyright": "rights to check",
    },
}
