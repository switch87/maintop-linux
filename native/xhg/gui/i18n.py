# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The window's texts in Dutch, chosen from the system language. Labels of the vendor tool
(PRT ORIGIN: and so on) stay as they are, so they can be found in its manual."""
import os

NL = {
    "XP600 calibration (maintop-linux)": "XP600-kalibratie (maintop-linux)",
    "Read from printer": "Uitlezen",
    "Reading...": "Bezig met uitlezen...",
    "Read from the printer.": "Uitgelezen.",
    "Not read yet.": "Nog niet uitgelezen.",
    "Nothing here yet.": "Hier staat nog niets.",
    "Info": "Info",
    "Print setup": "Printinstellingen",
    "Paper": "Papier",
    "Alignment": "Uitlijning",
    "Maintenance": "Onderhoud",
    "Station": "Station",
    "Machine": "Machine",
    "Others": "Overige",
    "Query": "Vraag",
    "Offset": "Plaats",
    "Value": "Waarde",
    "Origin": "Nulpunt",
    "Origin test": "Nulpunttest",
    "Print origin test...": "Nulpunttest printen...",
    "The origin test is an L of 100 x 50 mm whose corner is the page origin: the top left corner "
    "of every page you print. Measure it on the paper to see where your prints land.":
        "De nulpunttest is een L van 100 x 50 mm met de hoek op het nulpunt van de pagina: de hoek "
        "linksboven van elke pagina die je print. Meet hem op het papier om te zien waar je prints komen.",
    "This prints the origin test: 120 x 70 mm, a little black ink. Is the paper ready?":
        "Dit print de nulpunttest: 120 x 70 mm, een beetje zwarte inkt. Ligt het papier klaar?",
    "Printing the origin test...": "Bezig met de nulpunttest...",
    "Origin test printed.": "Nulpunttest geprint.",
}


def language(environ=os.environ):
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = environ.get(var)
        if value:
            return value.split(":")[0][:2]
    return "en"


def tr(text, lang=None):
    return NL.get(text, text) if (lang or language()) == "nl" else text
