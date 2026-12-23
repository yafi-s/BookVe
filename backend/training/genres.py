"""Which reader shelves count as a genre or a theme, and how the shelves of a book become its labels."""

from __future__ import annotations

from typing import Dict, List, Tuple

# label: the shelves that mean it
GENRES = {
    "Fantasy": "fantasy high-fantasy epic-fantasy fantasy-fiction",
    "Science Fiction": "science-fiction sci-fi scifi sf",
    "Mystery": "mystery mysteries murder-mystery detective cozy-mystery",
    "Thriller": "thriller thrillers suspense psychological-thriller",
    "Crime": "crime crime-fiction true-crime noir",
    "Romance": "romance contemporary-romance historical-romance romantic",
    "Historical Fiction": "historical-fiction historicalfiction historical-novels",
    "Horror": "horror",
    "Young Adult": "young-adult ya ya-fiction young-adult-fiction teen-fiction",
    "Children's": "childrens children-s children-s-books childrens-books kids-books picture-books middle-grade",
    "Classics": "classics classic classic-literature classic-fiction",
    "Literary Fiction": "literary-fiction literary",
    "Contemporary": "contemporary contemporary-fiction realistic-fiction",
    "Graphic Novels": "graphic-novels graphic-novel comics comic-books",
    "Biography": "biography biographies biographical",
    "Memoir": "memoir memoirs autobiography",
    "History": "history",
    "Science": "science popular-science",
    "Philosophy": "philosophy",
    "Psychology": "psychology",
    "Business": "business economics entrepreneurship",
    "Self-Help": "self-help personal-development self-improvement",
    "Religion": "religion christian spirituality christianity theology",
    "Politics": "politics political",
    "Travel": "travel",
    "Humor": "humor humour comedy funny",
    "Poetry": "poetry",
    "Short Stories": "short-stories",
    "Drama": "plays",
    "Art": "art",
    "Food": "food cookbooks cooking",
    "Nature": "nature",
    "Paranormal": "paranormal paranormal-romance urban-fantasy",
    "Essays": "essays",
}

NONFICTION = {
    "Art",
    "Biography",
    "Business",
    "Essays",
    "Food",
    "History",
    "Memoir",
    "Nature",
    "Philosophy",
    "Politics",
    "Psychology",
    "Religion",
    "Science",
    "Self-Help",
    "Travel",
}

THEMES = {
    "magic": "magic",
    "coming of age": "coming-of-age",
    "friendship": "friendship",
    "family": "family",
    "war": "war",
    "dystopia": "dystopian dystopia dystopias distopian",
    "vampires": "vampires vampire",
    "witches": "witches",
    "wizards": "wizards",
    "werewolves": "werewolves werewolf",
    "mythology": "mythology",
    "post-apocalyptic": "post-apocalyptic apocalyptic",
    "magical realism": "magical-realism magic-realism",
    "time travel": "time-travel",
    "space": "space space-opera",
    "aliens": "aliens",
    "dragons": "dragons",
    "demons": "demons",
    "ghosts": "ghosts ghost",
    "faeries": "fae faeries fairies",
    "zombies": "zombies",
    "gods": "gods",
    "fairy tales": "fairy-tales retellings fairytales",
    "angels": "angels",
    "survival": "survival",
    "spies": "espionage spy spies",
    "murder": "murder",
    "police work": "police-procedural police",
    "psychological": "psychological",
    "love triangle": "love-triangle",
    "enemies to lovers": "enemies-to-lovers",
    "friends to lovers": "friends-to-lovers",
    "gothic": "gothic",
    "satire": "satire",
    "feminism": "feminism feminist",
    "race": "race",
    "LGBTQ+": "lgbt lgbtq queer",
    "mental health": "mental-illness mental-health",
    "grief": "grief",
    "death": "death",
    "abuse": "abuse",
    "addiction": "addiction",
    "boarding school": "boarding-school",
    "college": "college",
    "high school": "high-school",
    "World War II": "wwii world-war-ii ww2 world-war-2",
    "the Holocaust": "holocaust",
    "World War I": "world-war-i wwi",
    "civil war": "civil-war",
    "medieval": "medieval",
    "Victorian era": "victorian",
    "19th century": "19th-century",
    "royalty": "royalty",
    "pirates": "pirates",
    "military life": "military",
    "politics": "politics",
    "faith": "religion faith",
    "Africa": "africa",
    "India": "india",
    "China": "china",
    "Japan": "japan",
    "Russia": "russia",
    "Ireland": "ireland",
    "France": "france paris",
    "Italy": "italy",
    "London": "london",
    "New York": "new-york new-york-city",
    "the American South": "southern",
    "animals": "animals",
    "dogs": "dogs",
    "cats": "cats",
    "horses": "horses",
    "food": "food",
    "music": "music",
    "sports": "sports",
    "steampunk": "steampunk",
    "cyberpunk": "cyberpunk",
    "alternate history": "alternate-history",
    "artificial intelligence": "artificial-intelligence robots",
    "superheroes": "superheroes",
    "leadership": "leadership",
    "productivity": "productivity",
    "creativity": "creativity",
    "writing": "writing",
    "physics": "physics",
    "evolution": "evolution",
    "medicine": "medicine medical",
    "nature": "nature environment",
    "adventure": "adventure",
    "books about books": "books-about-books",
    "revenge": "revenge",
    "slavery": "slavery",
    "immigration": "immigration immigrants",
    "marriage": "marriage",
    "small-town life": "small-town",
    "serial killers": "serial-killers serial-killer",
    "noir": "noir",
    "heists": "heist",
    "assassins": "assassins",
    "political intrigue": "kingdom-politics political-intrigue",
    "quests": "quest",
}

WITH_NONFICTION = NONFICTION | {"Humor", "Classics", "Young Adult", "Graphic Novels"}
EXPLICIT = ("erotica", "erotic", "smut", "erotic-romance", "bdsm", "hot-hot-hot")
BOOKKEEPING = ("to-read", "currently-reading", "favorites")


def _count(shelves: Dict[str, int], groups: Dict[str, str]) -> List[Tuple[str, int]]:
    totals = {label: sum(shelves.get(name, 0) for name in names.split()) for label, names in groups.items()}
    return sorted(totals.items(), key=lambda item: -item[1])


def labels(shelves: Dict[str, int]) -> Tuple[List[str], List[str]]:
    """(at most 4 genres, at most 6 themes) from how many readers used each shelf."""
    counted = _count(shelves, GENRES)
    top = counted[0][1] or 1
    genres = [genre for genre, count in counted if count >= 0.16 * top and count >= 8][:4]
    if genres and genres[0] in NONFICTION:
        genres = [genre for genre in genres if genre in WITH_NONFICTION]
    taken = {genre.lower() for genre in genres}
    themes = [theme for theme, count in _count(shelves, THEMES) if count >= max(6, 0.012 * top)]
    return genres, [theme for theme in themes if theme.lower() not in taken][:6]


def is_explicit(shelves: Dict[str, int]) -> bool:
    busiest = max([count for name, count in shelves.items() if name not in BOOKKEEPING] + [1])
    return sum(shelves.get(name, 0) for name in EXPLICIT) >= 0.06 * busiest
