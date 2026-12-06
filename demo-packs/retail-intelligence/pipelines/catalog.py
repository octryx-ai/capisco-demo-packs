"""Product categories by the declared keyword rule product-category/v1 (Online Retail II has no category column).

The first category whose keyword appears as a word in the description wins; anything else is 'Other'.
"""
from __future__ import annotations

import re

CATEGORY_RULE = "product-category/v1"
# Order matters: 'CHRISTMAS LIGHTS' is seasonal, 'LUNCH BAG' is kitchen, 'HEART T-LIGHT HOLDER' is lights.
CATEGORIES = (
    ("Seasonal", ("CHRISTMAS", "XMAS", "ADVENT", "EASTER", "SANTA", "REINDEER", "SNOWFLAKE", "BAUBLE", "HALLOWEEN",
                  "VALENTINE", "NATIVITY", "STAR TREE")),
    ("Lights and candles", ("LIGHT", "LIGHTS", "T-LIGHT", "CANDLE", "CANDLES", "LANTERN", "LAMP", "NIGHTLIGHT",
                            "TEALIGHT", "INCENSE")),
    ("Toys and kids", ("TOY", "TOYS", "DOLL", "DOLLY", "GAME", "PUZZLE", "JIGSAW", "CHILDREN", "CHILDRENS", "KIDS",
                       "SPACEBOY", "TEDDY", "SKIPPING", "BALLOON", "BALLOONS", "PLAYHOUSE", "CIRCUS", "CRAYONS",
                       "SKITTLES", "SNAKES", "BINGO", "SPINNING", "GLIDERS", "PIGGY", "DOMINOES", "MARBLES",
                       "KNITTING", "FELTCRAFT")),
    ("Kitchen and dining", ("MUG", "MUGS", "CUP", "CUPS", "PLATE", "PLATES", "BOWL", "BOWLS", "TEA", "TEACUP", "CAKE",
                            "CAKESTAND", "KITCHEN", "SPOON", "SPOONS", "NAPKIN", "NAPKINS", "BAKING", "LUNCH",
                            "BOTTLE", "JUG", "APRON", "TRAY", "CUTLERY", "COASTER", "COASTERS", "EGG", "JAM",
                            "RECIPE", "PANTRY", "CHOPSTICKS", "TUMBLER", "TOAST", "CASES", "BREAD", "MOULD",
                            "TEAPOT", "POPCORN", "COFFEE", "COOKIE", "PAN", "BEAKER", "GLASSES")),
    ("Paper and craft", ("CARD", "CARDS", "WRAP", "PAPER", "NOTEBOOK", "PEN", "PENS", "PENCIL", "PENCILS", "STICKER",
                         "STICKERS", "ENVELOPE", "TAPE", "CALENDAR", "BOOK", "CRAFT", "CHALK", "RIBBON", "RIBBONS",
                         "GIFT", "TISSUE", "ERASER", "STAMP", "SKETCHBOOK", "SEWING", "PAINT", "MODELLING",
                         "COLOURING", "TISSUES", "MEMOBOARD", "CHALKBOARD")),
    ("Bags and storage", ("BAG", "BAGS", "BASKET", "BOX", "BOXES", "TIN", "TINS", "STORAGE", "HAMPER", "TRUNK",
                          "JAR", "CRATE", "CRATES", "HOLDALL", "SHOPPER", "DRAWER", "CHEST", "CABINET",
                          "CONTAINER")),
    ("Garden and outdoor", ("GARDEN", "BIRD", "BIRDHOUSE", "WATERING", "PICNIC", "POT", "HERB", "PARASOL",
                            "UMBRELLA", "PLANTER", "FLOWER", "TRELLIS", "WINDMILL", "BUNNY", "BIRDCAGE",
                            "HAMMOCK", "GARDENERS", "TORCH")),
    ("Fashion and accessories", ("NECKLACE", "BRACELET", "EARRINGS", "RING", "HAIR", "PURSE", "SCARF", "HAT",
                                 "GLOVES", "JEWEL", "JEWELLERY", "CHARM", "BROOCH", "WALLET", "HAIRCLIP",
                                 "DIAMANTE", "SLIPPERS", "MIRROR", "HANDBAG", "COMPACT", "WARMER", "GLOSS",
                                 "CLIPS", "FAN", "SOMBRERO")),
    ("Home decor", ("SIGN", "FRAME", "HEART", "HEARTS", "CLOCK", "CUSHION", "DOORMAT", "HOOK", "HOOKS", "HANGER",
                    "HANGING", "WALL", "ORNAMENT", "DECORATION", "VASE", "WREATH", "BUNTING", "GARLAND", "DOOR",
                    "PHOTO", "CHANDELIER", "THROW", "QUILT", "BLANKET", "PLAQUE", "BELL", "BELLS", "DOORSTOP",
                    "BOARD", "BLOCK", "RACK", "PEGS", "STAR", "DUCKS")),
)
OTHER = "Other"
CATEGORY_NAMES = tuple(name for name, _ in CATEGORIES) + (OTHER,)
_PATTERNS = tuple((name, re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b"))
                  for name, words in CATEGORIES)


def category_of(description: str) -> str:
    text = (description or "").upper()
    for name, pattern in _PATTERNS:
        if pattern.search(text):
            return name
    return OTHER
