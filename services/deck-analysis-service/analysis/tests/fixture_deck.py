"""Test fixture: the Korvold deck from the V3 Synergy mockup.

DATA is copied verbatim from the DATA array in docs/reference/mockups/V3Synergy.dc.html:
[card name, mockup category, [mockup keyword names]], 66 rows. The keyword names map to
keyword ids through config/rules/keywords.yaml (for example "Sac outlet" -> "sac_outlet").
"""

from __future__ import annotations

from analysis.types import ENABLER, PAYOFF, CardTag, DeckCard

# (card name, mockup category, mockup keyword names)
DATA = [
["Korvold, Fae-Cursed King","Commander",["Sac trigger","Sac outlet","Draw"]],["Mayhem Devil","Payoffs",["Sac trigger"]],["Juri, Master of the Revue","Payoffs",["Sac trigger"]],["Mazirek, Kraul Death Priest","Payoffs",["Sac trigger"]],["Mirkwood Bats","Payoffs",["Sac trigger"]],["Ravenous Squirrel","Payoffs",["Sac trigger","Sac outlet","Draw"]],
["Blood Artist","Payoffs",["Dies trigger"]],["Zulaport Cutthroat","Payoffs",["Dies trigger"]],["Pitiless Plunderer","Payoffs",["Dies trigger","Treasure"]],["Bastion of Remembrance","Payoffs",["Dies trigger","Makes tokens"]],["Grave Pact","Payoffs",["Dies trigger"]],["Dictate of Erebos","Payoffs",["Dies trigger"]],["Butcher of Malakir","Payoffs",["Dies trigger"]],["Revel in Riches","Payoffs",["Dies trigger","Treasure"]],["Yahenni, Undying Partisan","Payoffs",["Dies trigger","Sac outlet"]],
["Viscera Seer","Sac outlets",["Sac outlet"]],["Carrion Feeder","Sac outlets",["Sac outlet"]],["Ashnod's Altar","Sac outlets",["Sac outlet","Ramp"]],["Phyrexian Altar","Sac outlets",["Sac outlet","Ramp"]],["Goblin Bombardment","Sac outlets",["Sac outlet"]],["Witch's Oven","Sac outlets",["Sac outlet","Food"]],["Priest of Forgotten Gods","Sac outlets",["Sac outlet","Draw"]],["Plaguecrafter","Sac outlets",["Sac outlet"]],["Fiend Artisan","Sac outlets",["Sac outlet","Tutor"]],["Woe Strider","Sac outlets",["Sac outlet","Makes tokens","Recursion"]],["Ruthless Technomancer","Sac outlets",["Sac outlet","Treasure","Recursion"]],
["Gilded Goose","Fodder",["Food","Ramp"]],["Savvy Hunter","Fodder",["Food","Sac outlet","Draw"]],["Academy Manufactor","Fodder",["Food","Treasure","Makes tokens"]],["Bitterblossom","Fodder",["Makes tokens"]],["Chatterfang, Squirrel General","Fodder",["Makes tokens","Sac outlet"]],["Gyome, Master Chef","Fodder",["Food"]],["Peregrin Took","Fodder",["Food","Draw"]],
["Cauldron Familiar","Recursion",["Recursion"]],["Bloodghast","Recursion",["Recursion"]],["Eternal Witness","Recursion",["Recursion"]],
["Tireless Provisioner","Ramp",["Food","Treasure","Ramp"]],["Dockside Extortionist","Ramp",["Treasure","Ramp"]],["Old Gnawbone","Ramp",["Treasure"]],["Sol Ring","Ramp",["Ramp"]],["Arcane Signet","Ramp",["Ramp"]],["Fellwar Stone","Ramp",["Ramp"]],["Rampant Growth","Ramp",["Ramp"]],["Nature's Lore","Ramp",["Ramp"]],["Farseek","Ramp",["Ramp"]],["Three Visits","Ramp",["Ramp"]],["Cultivate","Ramp",["Ramp"]],["Kodama's Reach","Ramp",["Ramp"]],
["Trail of Crumbs","Card draw",["Food","Sac trigger","Draw"]],["Skullclamp","Card draw",["Dies trigger","Draw"]],["Deadly Dispute","Card draw",["Sac outlet","Treasure","Draw"]],["Village Rites","Card draw",["Sac outlet","Draw"]],["Grim Haruspex","Card draw",["Dies trigger","Draw"]],["Midnight Reaper","Card draw",["Dies trigger","Draw"]],["Moldervine Reclamation","Card draw",["Dies trigger","Draw"]],["Tireless Tracker","Card draw",["Draw"]],
["Demonic Tutor","Tutors",["Tutor"]],["Vampiric Tutor","Tutors",["Tutor"]],
["Beast Within","Removal",["Removal","Makes tokens"]],["Chaos Warp","Removal",["Removal"]],["Assassin's Trophy","Removal",["Removal"]],["Vandalblast","Removal",["Removal"]],["Kolaghan's Command","Removal",["Removal","Recursion"]],
["Damnation","Board wipes",["Wipe"]],["Blasphemous Act","Board wipes",["Wipe"]],["Toxic Deluge","Board wipes",["Wipe"]]
]

# Keywords whose role on every card is "payoff"; all other keywords are "enabler".
PAYOFF_KEYWORDS = {"sac_trigger", "dies_trigger"}

# The mockup gives no card types, so each category gets a representative type line.
TYPE_BY_CATEGORY = {
    "Commander": "Legendary Creature — Dragon Noble",
    "Payoffs": "Creature",
    "Sac outlets": "Creature",
    "Fodder": "Creature",
    "Recursion": "Creature",
    "Ramp": "Sorcery",
    "Card draw": "Instant",
    "Tutors": "Sorcery",
    "Removal": "Sorcery",
    "Board wipes": "Sorcery",
}


def korvold_deck(rules) -> list[DeckCard]:
    """The 66 mockup cards plus 34 Swamps: 100 cards in total. Korvold is the commander."""
    id_by_name = {k.name: k.id for k in rules.keywords}
    deck: list[DeckCard] = []
    for n, (name, category, keyword_names) in enumerate(DATA, start=1):
        is_commander = category == "Commander"
        tags = []
        for keyword_name in keyword_names:
            keyword_id = id_by_name[keyword_name]
            role = PAYOFF if keyword_id in PAYOFF_KEYWORDS else ENABLER
            tags.append(CardTag(keyword=keyword_id, role=role, source="regex"))
        deck.append(DeckCard(
            oracle_id=f"oid-{n}",
            name=name,
            qty=1,
            board="commander" if is_commander else "main",
            type_line=TYPE_BY_CATEGORY[category],
            cmc=3,
            color_identity=["B", "R", "G"] if is_commander else ["B"],
            tags=tags,
        ))
    deck.append(DeckCard(
        oracle_id=f"oid-{len(DATA) + 1}",
        name="Swamp",
        qty=34,
        board="main",
        type_line="Basic Land — Swamp",
        cmc=0,
        color_identity=["B"],
    ))
    return deck
