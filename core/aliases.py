"""One vocabulary for the parser and the search index (plan §5.8)."""

CLASS_ALIASES: dict[str, tuple[str, ...]] = {
    "person": (
        "person",
        "persons",
        "people",
        "man",
        "men",
        "woman",
        "women",
        "someone",
        "somebody",
        "intruder",
        "intruders",
        "individual",
        "pedestrian",
        "boy",
        "girl",
        "child",
        "children",
        "guy",
        "driver",
        "guard",
        "visitor",
        "courier",
        "stranger",
    ),
    "truck": ("truck", "trucks", "pickup", "pickups", "lorry", "lorries", "f150"),
    "car": (
        "car",
        "cars",
        "vehicle",
        "vehicles",
        "sedan",
        "suv",
        "hatchback",
        "coupe",
        "van",
        "taxi",
        "jeep",
    ),
    "bus": ("bus", "buses", "minibus"),
    "motorcycle": ("motorcycle", "motorbike", "scooter", "moped"),
    "bicycle": ("bicycle", "bike", "cyclist"),
    "animal": ("animal", "dog", "cat", "horse", "cow"),
}

WORD_TO_CLASS = {word: cls for cls, words in CLASS_ALIASES.items() for word in words}

MAKES = (
    "ford",
    "toyota",
    "honda",
    "tesla",
    "hyundai",
    "maruti",
    "suzuki",
    "tata",
    "mahindra",
    "chevrolet",
    "chevy",
    "bmw",
    "audi",
    "mercedes",
    "nissan",
    "kia",
    "volkswagen",
)

COLOURS = {
    "red": "red",
    "blue": "blue",
    "green": "green",
    "yellow": "yellow",
    "white": "white",
    "black": "black",
    "dark": "black",
    "grey": "grey",
    "gray": "grey",
    "silver": "silver",
    "brown": "brown",
    "orange": "orange",
    "purple": "purple",
}

# Longest phrases first, so "car park" wins over "car".
ZONE_ALIASES: tuple[tuple[str, str], ...] = (
    ("building entrance", "building_entrance"),
    ("restricted area", "restricted_area"),
    ("restricted zone", "restricted_area"),
    ("perimeter fence", "perimeter_fence"),
    ("parking area", "parking"),
    ("parking lot", "parking"),
    ("parking bay", "parking"),
    ("front door", "building_entrance"),
    ("front gate", "main_gate"),
    ("main gate", "main_gate"),
    ("car park", "parking"),
    ("perimeter", "perimeter_fence"),
    ("entrance", "building_entrance"),
    ("driveway", "driveway"),
    ("doorway", "building_entrance"),
    ("parking", "parking"),
    ("garage", "garage"),
    ("porch", "building_entrance"),
    ("fence", "perimeter_fence"),
    ("gate", "main_gate"),
)

ZONES = tuple(sorted({zone for _, zone in ZONE_ALIASES}))


def normalise_text(text: str) -> str:
    """Lower-case and join split spellings (F-150, pick-up, restricted_area)."""
    text = text.lower().replace("_", " ")
    for pattern, joined in (("f-150", "f150"), ("f 150", "f150"), ("pick-up", "pickup")):
        text = text.replace(pattern, joined)
    return text


def canonical_class(word: str) -> str | None:
    return WORD_TO_CLASS.get(normalise_text(word.strip()))
