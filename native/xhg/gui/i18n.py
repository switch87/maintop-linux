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
    "Media": "Media",
    "Medium:": "Medium:",
    "A medium is a set of ink settings with a name. Pick it under Medium in the print dialog. "
    "1 is the ink MainTop gives, 0 is none. Print the ink test on the material. First choose Colour "
    "under pure black, then Most drops a pixel (0 is no limit); change one ink only if a colour is "
    "still wrong. Print the test again: its last row shows all settings of the medium together.":
        "Een medium is een set inktinstellingen met een naam. Kies het bij Medium in het printvenster. "
        "1 is de inkt die MainTop geeft, 0 is geen inkt. Print de inkttest op het materiaal. Kies eerst "
        "Kleur onder zuiver zwart en dan Meeste druppels per pixel (0 is geen limiet); verander een aparte "
        "inkt enkel als een kleur dan nog niet klopt. Print de test opnieuw: de laatste rij toont alle "
        "instellingen van het medium samen.",
    "New...": "Nieuw...",
    "Delete...": "Verwijderen...",
    "Ink amount (Intensity):": "Hoeveelheid inkt (Intensity):",
    " (most ink)": " (meeste inkt)",
    " (least ink)": " (minste inkt)",
    "Colour under pure black:": "Kleur onder zuiver zwart:",
    "Black ink (K):": "Zwarte inkt (K):",
    "Cyan ink (C):": "Cyaan inkt (C):",
    "Magenta ink (M):": "Magenta inkt (M):",
    "Yellow ink (Y):": "Gele inkt (Y):",
    "Most drops a pixel:": "Meeste druppels per pixel:",
    "no limit": "geen limiet",
    "Deep black (full black ink for very dark colours, for textile)":
        "Diep zwart (volle zwarte inkt voor heel donkere kleuren, voor textiel)",
    "Drops a pixel": "Druppels per pixel",
    "Black": "Zwart",
    "Almost black": "Bijna zwart",
    "Dark grey": "Donkergrijs",
    "Dark red": "Donkerrood",
    "Red": "Rood",
    "Blue": "Blauw",
    "Green": "Groen",
    "MainTop": "MainTop",
    "There is no colour table for this Intensity.": "Er is geen kleurentabel voor deze Intensity.",
    "{} saved.": "{} bewaard.",
    "Save the changes to {}?": "De wijzigingen aan {} bewaren?",
    "New medium": "Nieuw medium",
    "Name of the medium (it starts with the settings you see now):":
        "Naam van het medium (het begint met de instellingen die je nu ziet):",
    "Delete the medium {}?": "Het medium {} verwijderen?",
    "{} deleted.": "{} verwijderd.",
    "The media are in the print dialog.": "De media staan in het printvenster.",
    "Saved, but not in the print dialog yet: {}": "Bewaard, maar nog niet in het printvenster: {}",
    "install the print queue first: sudo cups/install.sh":
        "installeer eerst de printwachtrij: sudo cups/install.sh",
    "no permission to change the print queue": "geen toestemming om de printwachtrij te wijzigen",
    "Print ink test...": "Inkttest printen...",
    "This prints the ink test at Intensity {}: about {} x {} cm. Is the material ready?":
        "Dit print de inkttest op Intensity {}: ongeveer {} x {} cm. Ligt het materiaal klaar?",
    "Printing the ink test...": "Bezig met de inkttest...",
    "Ink test printed.": "Inkttest geprint.",
    "ink test": "inkttest",
    "This medium": "Dit medium",
    "Small text, black on white and white on black, with the settings of this medium":
        "Kleine tekst, zwart op wit en wit op zwart, met de instellingen van dit medium",
    "Update print dialog": "Printvenster bijwerken",
    "A print is still going on, and closing this window can stop it halfway. Close anyway?":
        "Er loopt nog een print, en dit venster sluiten kan die halverwege stoppen. Toch sluiten?",
    "Colour under pure black": "Kleur onder zuiver zwart",
    "Black ink (K), without colour under it": "Zwarte inkt (K), zonder kleur eronder",
    "Cyan ink (C)": "Cyaan inkt (C)",
    "Magenta ink (M)": "Magenta inkt (M)",
    "Yellow ink (Y)": "Gele inkt (Y)",
    "Most drops a pixel, on black": "Meeste druppels per pixel, op zwart",
    "Most drops a pixel, on dark red": "Meeste druppels per pixel, op donkerrood",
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
