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
    "Firmware: {}": "Firmware: {}",
    "Save backup": "Back-up maken",
    "Compare with backup...": "Vergelijken met back-up...",
    "Backup saved: {}": "Back-up bewaard: {}",
    "No differences.": "Geen verschillen.",
    "Save board log...": "Logboek bewaren...",
    "Reading the board's log...": "Bezig met het logboek uit te lezen...",
    "Board log saved: {}": "Logboek bewaard: {}",
    "Save": "Bewaren",
    "Print BI-DIR pattern...": "BI-DIR-patroon printen...",
    "Print the pattern and find the number under the lines that line up best. Type that number "
    "in ADJUST and press Save; a backup of all parameters is made first, and the printer's panel "
    "must show IDLE. Then print the pattern again: the best lines should now be at 0.":
        "Print het patroon en zoek het getal onder de lijnen die het best op elkaar aansluiten. Typ dat "
        "getal bij ADJUST en druk op Bewaren; eerst wordt een back-up van alle parameters gemaakt, en het "
        "paneel van de printer moet IDLE tonen. Print het patroon daarna opnieuw: de beste lijnen staan "
        "dan op 0.",
    "now {}": "nu {}",
    "Nothing to change.": "Er is niets te veranderen.",
    "BI-DIR {} goes from {} to {}. A backup of all parameters is saved first, and the printer's panel "
    "must show IDLE. Save?":
        "BI-DIR {} gaat van {} naar {}. Eerst wordt een back-up van alle parameters bewaard, en het paneel "
        "van de printer moet IDLE tonen. Bewaren?",
    "Saving BI-DIR...": "Bezig met BI-DIR te bewaren...",
    "BI-DIR {} saved: {}.": "BI-DIR {} bewaard: {}.",
    "The board still reports {}.": "Het board meldt nog altijd {}.",
    "This prints the BI-DIR pattern at speed HIGH: about 24 x 5 cm, a little ink. Is the paper ready?":
        "Dit print het BI-DIR-patroon op snelheid HIGH: ongeveer 24 x 5 cm, een beetje inkt. Ligt het "
        "papier klaar?",
    "Printing the BI-DIR pattern...": "Bezig met het BI-DIR-patroon...",
    "BI-DIR pattern printed.": "BI-DIR-patroon geprint.",
    "The board refused the setting: put the printer's panel on the IDLE screen (press cancel until IDLE "
    "shows) and try again.":
        "Het board weigerde de instelling: zet het paneel van de printer op het IDLE-scherm (druk op "
        "annuleren tot IDLE verschijnt) en probeer opnieuw.",
    "Nozzle check and cleaning are on the printer's panel: OPERATION, then PRINT NOZZLE or CLEANING "
    "(automatic, or pump, wipe and nozzle clean by hand).":
        "De spuitmondtest en het reinigen zitten op het paneel van de printer: OPERATION, dan PRINT NOZZLE "
        "of CLEANING (automatisch, of met de hand pompen, wissen en spuitmonden reinigen).",
    "Cap, wipe and spit settings are on the printer's panel: SETUP, then STATION SETUP.":
        "De instellingen van dop, wisser en spuwen zitten op het paneel van de printer: SETUP, dan "
        "STATION SETUP.",
    "Machine settings are on the printer's panel: SETUP, then SYSTEM SETUP (MACHINE SET: hold the right key "
    "and press confirm; set by the factory).":
        "De machine-instellingen zitten op het paneel van de printer: SETUP, dan SYSTEM SETUP (MACHINE SET: "
        "houd de rechtertoets in en druk op bevestigen; ingesteld door de fabriek).",
}


def language(environ=os.environ):
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = environ.get(var)
        if value:
            return value.split(":")[0][:2]
    return "en"


def tr(text, lang=None):
    return NL.get(text, text) if (lang or language()) == "nl" else text
