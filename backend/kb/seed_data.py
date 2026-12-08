"""Starter dataset so the app is useful and testable on first launch.

IMPORTANT: this is sample data. Region names are the six official Leonida
regions. Everything else (item positions, mission prep templates, tips) is a
starter placeholder marked `source = "starter"` and `verified = 0`. Positions
use the app's own 0..10000 grid and are not real in-game locations. Replace or
extend it with a real community export through `scripts/ingest_kb.py` or the
drag-and-drop importer in the HUD.
"""

from __future__ import annotations

REGIONS = [
    ("vice-city", "Vice City", "The neon coast. Beaches, port, dense streets and the most police attention."),
    ("leonida-keys", "Leonida Keys", "Island chain to the south. Bridges, boats and long open water."),
    ("grassrivers", "Grassrivers", "Wetlands and swamp. Airboats, gators and very few roads."),
    ("port-gellhorn", "Port Gellhorn", "Faded coast town. Motels, strip malls and a raceway."),
    ("ambrosia", "Ambrosia", "Sugar country. Industry, back roads and biker territory."),
    ("mount-kalaga", "Mount Kalaga National Park", "Northern backcountry. Trails, hunting and off-road terrain."),
]

# name, region, aliases, x, y
ZONES = [
    ("Ocean Beach", "Vice City", "OCEAN BCH", 8350, 6900),
    ("Little Cuba", "Vice City", "LITTLE CUBA", 7700, 6650),
    ("Southside", "Vice City", "SOUTH SIDE", 7750, 7150),
    ("Downtown", "Vice City", "DOWNTOWN VICE CITY", 7950, 6400),
    ("VC Port", "Vice City", "VICE CITY PORT,VICEPORT", 8050, 7350),
    ("Tisha-Wocka", "Vice City", "TISHA WOCKA,TISHAWOCKA", 7350, 6300),
    ("Abismo Key", "Leonida Keys", "ABISMO", 6400, 9100),
    ("Lower Keys", "Leonida Keys", "", 5200, 9500),
    ("Buckskin Swamp", "Grassrivers", "BUCKSKIN", 5600, 6900),
    ("Thrillbilly Mud Club", "Grassrivers", "THRILLBILLY", 5100, 6300),
    ("Port Gellhorn Waterfront", "Port Gellhorn", "GELLHORN WATERFRONT", 1900, 2600),
    ("Gellhorn International Raceway", "Port Gellhorn", "GELLHORN RACEWAY,INTERNATIONAL RACEWAY", 2500, 2200),
    ("Ambrosia Town", "Ambrosia", "AMBROSIA", 5200, 4300),
    ("Allied Crystal Refinery", "Ambrosia", "ALLIED CRYSTAL,SUGAR REFINERY", 5550, 4600),
    ("Kalaga Trailhead", "Mount Kalaga National Park", "MOUNT KALAGA,KALAGA", 4700, 1500),
    ("Kalaga Backcountry", "Mount Kalaga National Park", "BACKCOUNTRY", 5300, 900),
]

# Starter items are marked source="starter", verified=0. The HUD tags them "Sample"
# and the handler is told to call them unverified.

# category, zone, label, dx, dy (offset from the zone anchor), extra note
_ITEM_SPECS = [
    # Vice City
    ("collectible_card", "Ocean Beach", "Card - boardwalk lifeguard hut", 120, 60, "Check the railing on the ocean side."),
    ("collectible_card", "Ocean Beach", "Card - hotel pool bar", -140, -90, "Behind the bar counter."),
    ("stunt_jump", "Ocean Beach", "Stunt jump - parking deck ramp", 60, -180, "Needs a fast bike or a light car."),
    ("hidden_package", "Ocean Beach", "Package - pier pilings", 260, 140, "Reach it by water."),
    ("gym", "Ocean Beach", "Beachfront gym", -60, 40, "Open-air equipment by the sand."),
    ("atm", "Ocean Beach", "ATM - boulevard corner", 20, -30, "Closest bank point to the beach strip."),
    ("collectible_card", "Little Cuba", "Card - bakery back room", 90, -40, "Through the side door."),
    ("collectible_card", "Little Cuba", "Card - domino park table", -110, 80, "Under the shelter."),
    ("fence", "Little Cuba", "Fence - pawn counter", 30, 150, "Moves jewelry and electronics."),
    ("shop", "Little Cuba", "Corner gun counter", -180, -120, "Sidearms and ammo."),
    ("collectible_card", "Southside", "Card - second floor balcony", 70, 40, "Above the convenience store."),
    ("stunt_jump", "Southside", "Stunt jump - canal embankment", -150, 110, "Line up from the alley."),
    ("atm", "Southside", "ATM - strip mall", 40, -90, ""),
    ("collectible_card", "Downtown", "Card - tower lobby desk", -40, 60, ""),
    ("stunt_jump", "Downtown", "Stunt jump - flyover gap", 180, -60, "Fast car, long run-up."),
    ("hidden_package", "Downtown", "Package - rooftop helipad", 90, 120, "Needs roof access."),
    ("shop", "Downtown", "Tailor and outfit shop", -120, -40, "Change outfit to drop an outfit ID."),
    ("hidden_package", "VC Port", "Package - container stack", 110, 90, "Climb the yellow crane ladder."),
    ("fence", "VC Port", "Fence - dockside warehouse", -70, 30, "Takes vehicles and bulk goods."),
    ("wildlife", "VC Port", "Brown pelican", 200, 160, "Common on the dock pilings."),
    ("collectible_card", "Tisha-Wocka", "Card - flea market stall", 40, 20, "Among the bootleg racks."),
    ("shop", "Tisha-Wocka", "Flea market stalls", -20, -30, "Cheap outfits."),
    # Leonida Keys
    ("collectible_card", "Abismo Key", "Card - beach bathroom deck", 60, 40, "On the back fence post."),
    ("wildlife", "Abismo Key", "Key deer", -90, 70, "Dawn and dusk near the scrub."),
    ("wildlife", "Abismo Key", "Bull shark", 320, 210, "Offshore, bring a boat."),
    ("hidden_package", "Abismo Key", "Package - sunken skiff", 240, -160, "Shallow dive."),
    ("stunt_jump", "Lower Keys", "Stunt jump - broken bridge span", 150, -40, "Full speed, do not brake."),
    ("collectible_card", "Lower Keys", "Card - bait shop cooler", -60, 90, ""),
    ("wildlife", "Lower Keys", "Manatee", 180, 130, "Slow water near the mangroves."),
    ("wildlife", "Lower Keys", "Roseate spoonbill", -200, -60, "Tidal flats."),
    ("fence", "Lower Keys", "Fence - marina office", 30, 30, "Good prices on boat parts."),
    ("atm", "Lower Keys", "ATM - marina store", 50, 20, "Only bank point for a long stretch."),
    # Grassrivers
    ("collectible_card", "Buckskin Swamp", "Card - gas station break room", 80, -50, "On top of the microwave."),
    ("wildlife", "Buckskin Swamp", "American alligator", -140, 120, "Sunning on the banks."),
    ("wildlife", "Buckskin Swamp", "Flamingo", 210, 60, "Shallow open water."),
    ("wildlife", "Buckskin Swamp", "Raccoon", 30, -160, "Around the dumpsters at night."),
    ("hidden_package", "Buckskin Swamp", "Package - stilt shack", -260, -90, "Airboat access only."),
    ("stunt_jump", "Thrillbilly Mud Club", "Stunt jump - mud pit tabletop", 60, 40, "Any off-roader."),
    ("collectible_card", "Thrillbilly Mud Club", "Card - announcer booth", -40, -70, ""),
    ("shop", "Thrillbilly Mud Club", "Off-road parts tent", 100, -20, "Tires and lift kits."),
    # Port Gellhorn
    ("collectible_card", "Port Gellhorn Waterfront", "Card - motel ice machine", 70, 30, ""),
    ("collectible_card", "Port Gellhorn Waterfront", "Card - fishing pier bench", -160, 110, ""),
    ("fence", "Port Gellhorn Waterfront", "Fence - pawn and gun", 40, -80, "Buys weapons too."),
    ("gym", "Port Gellhorn Waterfront", "Strip mall gym", -90, -50, ""),
    ("atm", "Port Gellhorn Waterfront", "ATM - payday loan front", 20, 60, ""),
    ("wildlife", "Port Gellhorn Waterfront", "Bald eagle", 280, -220, "Circling above the bay."),
    ("stunt_jump", "Gellhorn International Raceway", "Stunt jump - grandstand ramp", 50, 30, ""),
    ("collectible_card", "Gellhorn International Raceway", "Card - pit garage shelf", -60, 40, ""),
    ("shop", "Gellhorn International Raceway", "Tuner garage", 90, -60, "Performance upgrades."),
    # Ambrosia
    ("collectible_card", "Ambrosia Town", "Card - diner jukebox", 40, 30, ""),
    ("fence", "Ambrosia Town", "Fence - biker bar back room", -110, 60, "Fair prices, rough crowd."),
    ("gym", "Ambrosia Town", "Boxing gym", 80, -70, ""),
    ("atm", "Ambrosia Town", "ATM - main street bank", 10, 10, ""),
    ("hidden_package", "Allied Crystal Refinery", "Package - silo catwalk", 70, -40, "Guarded, go quiet."),
    ("stunt_jump", "Allied Crystal Refinery", "Stunt jump - cane loader ramp", -120, 90, ""),
    ("collectible_card", "Allied Crystal Refinery", "Card - shift office", 30, 60, ""),
    ("wildlife", "Allied Crystal Refinery", "White-tailed deer", 260, 200, "Cane field edges."),
    # Mount Kalaga
    ("collectible_card", "Kalaga Trailhead", "Card - ranger station board", 30, 20, ""),
    ("wildlife", "Kalaga Trailhead", "Black bear", 180, -140, "Keep your distance."),
    ("wildlife", "Kalaga Trailhead", "Wild turkey", -120, 80, ""),
    ("shop", "Kalaga Trailhead", "Outfitter cabin", 50, 40, "Rifles, bait and camping gear."),
    ("stunt_jump", "Kalaga Backcountry", "Stunt jump - quarry lip", 110, -30, "Dirt bike recommended."),
    ("hidden_package", "Kalaga Backcountry", "Package - fire lookout", -90, -160, "Long climb."),
    ("wildlife", "Kalaga Backcountry", "Leonida panther", 240, 90, "Rare. Night, far from roads."),
    ("collectible_card", "Kalaga Backcountry", "Card - hunting blind", -200, 130, ""),
]


def build_items() -> list[dict]:
    anchors = {name: (region, x, y) for name, region, _aliases, x, y in ZONES}
    items = []
    for index, (category, zone, label, dx, dy, extra) in enumerate(_ITEM_SPECS, start=1):
        region, zx, zy = anchors[zone]
        items.append(
            {
                "id": f"starter-{index:03d}",
                "name": label,
                "category": category,
                "region": region,
                "zone": zone,
                "x": zx + dx,
                "y": zy + dy,
                "notes": extra,
                "source": "starter",
                "verified": 0,
            }
        )
    return items


# Spoiler-free prep templates by job type. They describe preparation only,
# never story events. Import real per-mission notes later with a Markdown folder.
MISSIONS = [
    {
        "mission_name": "Armed robbery (template)",
        "recommended_weapons": "Rifle or SMG from the trunk, sidearm as backup, body armor",
        "recommended_companion": "Bring Lucia for crowd control and a second gun on the exit",
        "vehicle_advice": "Four-door with good acceleration. Park it facing the exit before you go in.",
        "missable_warnings": "Bank unbanked cash first. A failed job can cost what you are carrying.",
        "prep_notes": "Swap to a clean outfit and vehicle afterward if either gets ID'd.",
    },
    {
        "mission_name": "Vehicle tail or chase (template)",
        "recommended_weapons": "SMG or pistol you can fire while driving",
        "recommended_companion": "Either. A passenger who can shoot helps if it turns hot.",
        "vehicle_advice": "Something fast and common so it does not stand out. Full repair before starting.",
        "missable_warnings": "",
        "prep_notes": "Clear your wanted level before triggering the start marker.",
    },
    {
        "mission_name": "Boat run (template)",
        "recommended_weapons": "Rifle for range over open water",
        "recommended_companion": "Bring Jason if the job needs heavy lifting or boat handling",
        "vehicle_advice": "Leave a getaway car near the dock you plan to land at.",
        "missable_warnings": "Wildlife studies near the water are easy to grab on the way out.",
        "prep_notes": "Stock the trunk before you leave the mainland, shops are sparse in the Keys.",
    },
    {
        "mission_name": "Swamp pursuit (template)",
        "recommended_weapons": "Shotgun for close range, rifle for the open stretches",
        "recommended_companion": "Either",
        "vehicle_advice": "Airboat or a lifted off-roader. Road cars bog down.",
        "missable_warnings": "",
        "prep_notes": "Gators are a hazard on foot. Stay in the vehicle where you can.",
    },
    {
        "mission_name": "Quiet break-in (template)",
        "recommended_weapons": "Suppressed pistol. Leave the loud guns in the trunk.",
        "recommended_companion": "Bring Lucia for a low-profile entry",
        "vehicle_advice": "Park out of sight. A van hides the cargo on the way out.",
        "missable_warnings": "Look for a collectible inside, interiors can lock after the job.",
        "prep_notes": "Change outfit first if police already have yours on file.",
    },
    {
        "mission_name": "Warehouse shootout (template)",
        "recommended_weapons": "Rifle, shotgun, explosives if you have them, full armor",
        "recommended_companion": "Bring Jason for a straight fight",
        "vehicle_advice": "Armored or heavy vehicle for cover on arrival.",
        "missable_warnings": "",
        "prep_notes": "Top up ammo and snacks. Expect several waves.",
    },
    {
        "mission_name": "Delivery or smuggling run (template)",
        "recommended_weapons": "Sidearm only, keep the profile low",
        "recommended_companion": "Either",
        "vehicle_advice": "Plain truck or van. Avoid a vehicle police already have ID'd.",
        "missable_warnings": "",
        "prep_notes": "Plan a route that avoids toll booths and police stations.",
    },
    {
        "mission_name": "Backcountry hunt (template)",
        "recommended_weapons": "Scoped rifle, bait",
        "recommended_companion": "Either",
        "vehicle_advice": "Dirt bike or 4x4 for the trails.",
        "missable_warnings": "Animal studies in the park count toward completion, photograph before you shoot.",
        "prep_notes": "Buy supplies at the outfitter cabin, nothing else is close.",
    },
]

# title, category, body
DOCS = [
    (
        "Unbanked cash",
        "tip",
        "Cash you are carrying is at risk until you deposit it. Hit an ATM or bank before a job, a long drive "
        "through hostile turf, or anything likely to end in a shootout. OVERWATCH warns you once you cross your "
        "threshold. Set the threshold in the Criminal Profile panel.",
    ),
    (
        "What the police have on you",
        "tip",
        "Police can identify you by four things: face, outfit, weapon and vehicle. Track which ones are flagged in "
        "the Criminal Profile panel. Break line of sight first, then swap the flagged thing: new outfit at a shop, "
        "different car, holster the weapon.",
    ),
    (
        "Losing a wanted level",
        "tip",
        "Break line of sight, get off the main road, change vehicle out of view, and stay still or move slowly "
        "until the search ends. Shops and interiors work as cover once nobody sees you go in.",
    ),
    (
        "Trunk stashes",
        "tip",
        "Heavy weapons and spare gear live in your personal vehicles. Log what is in each trunk so the co-pilot can "
        "tell you which car to bring before a job. Say 'what's in the trunk' any time.",
    ),
    (
        "Fences",
        "tip",
        "Fences buy stolen goods. Different fences favor different goods: vehicles and bulk at docks and warehouses, "
        "jewelry and electronics at pawn counters. Sell before you bank so the money is clean in one trip.",
    ),
    (
        "Gyms",
        "tip",
        "Gyms raise stamina and strength over repeat visits. Short sessions between jobs add up.",
    ),
    (
        "Collectible cards",
        "tip",
        "Cards are small pickups hidden on ledges, counters and shelves, mostly indoors or just off the street. "
        "The co-pilot only calls one out when things are quiet and you are close.",
    ),
    (
        "Wildlife studies",
        "tip",
        "Each species needs to be studied once. Time of day and habitat matter: water birds on tidal flats, big "
        "predators far from roads at night. Check the tracker for what is left in your current region.",
    ),
    (
        "Stunt jumps",
        "tip",
        "A stunt jump counts when you land on your wheels past the target. Bring the right vehicle: light and fast "
        "for city ramps, a dirt bike off-road. Save a clip, the co-pilot keeps the last 60 seconds on tap.",
    ),
    (
        "Pistols",
        "weapon",
        "Concealable, usable from vehicles, quick to draw. Low stopping power at range. Good default for low-profile work.",
    ),
    (
        "SMGs",
        "weapon",
        "Best drive-by weapon. High rate of fire, short effective range. Burns ammo quickly.",
    ),
    (
        "Shotguns",
        "weapon",
        "Decisive at close range, weak past a few car lengths. Strong indoors and in swamp brush.",
    ),
    (
        "Rifles",
        "weapon",
        "All-round choice for planned fights. Accurate at range, loud, and usually kept in the trunk.",
    ),
    (
        "Sniper and scoped rifles",
        "weapon",
        "For open water, hunting and overwatch positions. Slow at close range, carry a sidearm with it.",
    ),
    (
        "Fast and common cars",
        "vehicle",
        "A quick sedan or hatchback blends into traffic and is easy to replace. Best pick for tails and getaways in the city.",
    ),
    (
        "Off-roaders and lifted trucks",
        "vehicle",
        "Needed in Grassrivers and Mount Kalaga. Slow on highways, unstoppable in mud and sand.",
    ),
    (
        "Motorcycles and dirt bikes",
        "vehicle",
        "Fast through gaps and the best tool for stunt jumps. No protection and no trunk.",
    ),
    (
        "Boats and airboats",
        "vehicle",
        "The Keys and the wetlands open up by water. Airboats cross shallows that stop everything else.",
    ),
    (
        "Vans",
        "vehicle",
        "Slow, roomy and anonymous. Good for cargo and for jobs where the crew rides together.",
    ),
    (
        "Voice commands",
        "help",
        "Say 'clip that' to save the last 60 seconds. 'Sitrep' for a status rundown. 'Not now' to hold routine tips "
        "for ten minutes. 'Found it' to check off the collectible you were just told about. 'What do they have on "
        "me' for police ID flags. 'What's in the trunk' for stashed gear.",
    ),
]
