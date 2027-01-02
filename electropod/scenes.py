"""Modèles de scènes ElectroPod : chaque phrase du storyboard devient un écran."""
import html
from pathlib import Path

from fontTools.ttLib import TTFont

FONTS = Path("assets/fonts")
SERIF = "instrument-serif-latin-400-italic"
SANS = "space-grotesk-latin-700-normal"
_cache: dict = {}


def width(text: str, name: str, size: float) -> float:
    if name not in _cache:
        font = TTFont(FONTS / f"{name}.woff2")
        _cache[name] = (font.getBestCmap(), font["hmtx"], font["head"].unitsPerEm)
    cmap, metrics, units = _cache[name]
    return sum(metrics[cmap[ord(c)]][0] if ord(c) in cmap else units * 0.5 for c in text) * size / units


def size_for(text: str, name: str, largest: int, room: int = 860) -> int:
    return min(largest, int(largest * room / max(width(text, name, largest), 1)))


def e(value) -> str:
    return html.escape(str(value).strip())


def line(text, largest=84) -> str:
    return f'<div class="mask"><div class="rise sans h1" style="font-size:{size_for(text, SANS, largest)}px">{e(text)}</div></div>'


def accent(text, largest=178) -> str:
    return f'<div class="mask"><div class="rise serif h2" style="font-size:{size_for(text, SERIF, largest)}px">{e(text)}</div></div>'


def big(text, largest, extra="") -> str:
    return f'<div class="pop serif bigserif" style="font-size:{size_for(text, SERIF, largest)}px" {extra}>{e(text)}</div>'


def intro(text) -> str:
    return f'<div class="sans h1 fade" style="font-size:{size_for(text, SANS, 78)}px">{e(text)}</div>' if text else ""


def sub(text) -> str:
    return f'<div class="fade sub" style="font-size:{size_for(text, SANS, 48)}px">{e(text)}</div>' if text else ""


def drawing(path: str, size: int = 340) -> str:
    return (f'<svg viewBox="0 0 100 100" width="{size}" height="{size}" fill="none" stroke="var(--acc)" stroke-width="11" '
            f'stroke-linecap="round" stroke-linejoin="round"><path class="draw" pathLength="1" d="{path}"/></svg>')


def wrap(text: str, size: int, room: int = 860) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and width(trial, SERIF, size) > room:
            lines.append(current)
            current = word
        else:
            current = trial
    return lines + [current]


def sentence(text: str) -> str:
    """Repli : la phrase elle-même, en grand."""
    for size in range(120, 40, -4):
        lines = wrap(text, size)
        if len(lines) * size * 1.18 <= 760:
            break
    return "".join(f'<div class="mask"><div class="rise serif phrase" style="--fs:{size}px">{html.escape(l)}</div></div>' for l in lines)


def items(values, largest=150) -> str:
    size = min(size_for(v, SERIF, largest) for v in values)
    return "".join(f'<div class="pop serif bigserif" style="font-size:{size}px">{e(v)}</div>' for v in values)


ACCROCHES = ("revele", "choc", "envol")  # écran d'ouverture animé des vidéos à un sujet


def hook(entry: dict) -> str:
    kind, top = entry["modele"], f'<div class="sans h1">{e(entry["sur"])}</div>'
    bottom = f'<div class="sans sub hs">{e(entry["sous"])}</div>' if entry.get("sous") else ""
    if kind == "revele":  # le mot s'ouvre et découvre ce qu'il cache
        word, hidden = str(entry["mot"]), str(entry["cache"])
        size = size_for(word, SERIF, 420)
        half = "".join(f'<div class="half {c}"><div class="serif" style="font-size:{size}px">{e(word)}</div></div>' for c in ("ht", "hb"))
        middle = f'<div class="rv">{half}<div class="sans hid" style="font-size:{size_for(hidden, SANS, 88, 820)}px">{e(hidden)}</div></div>'
    elif kind == "choc":  # le chiffre frappe l'écran
        value = str(entry["valeur"])
        middle = f'<div class="serif slam" style="font-size:{size_for(value, SERIF, 430)}px">{e(value)}</div>'
    else:  # envol : des éléments quittent leur place
        values = [str(v) for v in entry["elements"]][:4]
        middle = "".join(f'<div class="sans fly" style="font-size:{size_for(v, SANS, 56, 760)}px">{e(v)}</div>' for v in values)
        middle = f'<div class="flies">{middle}</div>'
    return top + middle + bottom


def scene(entry: dict, text: str) -> tuple[str, float]:
    """HTML d'un écran et délai du compteur. Toute entrée incomplète retombe sur la phrase."""
    try:
        kind = entry.get("modele")
        if kind in ACCROCHES:
            return hook(entry), 0
        if kind == "titre":
            return line(entry["ligne"]) + accent(entry["accent"]) + sub(entry.get("sous")), 0
        if kind == "chiffre":
            return intro(entry.get("intro")) + big(entry["valeur"], 420) + sub(entry.get("sous")), 0
        if kind == "avant_apres":
            before, after = int(entry["avant"]), int(entry["apres"])
            counter = big(str(before), 420, f'data-from="{before}" data-to="{after}"')
            return intro(entry.get("intro")) + counter + sub(entry.get("sous")), 0.9
        if kind == "source":
            card = (f'<div class="card pop"><div class="over sans">SOURCE</div><div class="serif paper" '
                    f'style="font-size:{size_for(entry["media"], SERIF, 132, 780)}px">{e(entry["media"])}</div>'
                    f'<div class="rule"></div><div class="sans lead">{e(entry["info"])}</div></div>')
            return card, 0
        if kind == "liste":
            values = [str(v) for v in entry["points"]][:3]
            steps = "".join(f'<div class="step pop"><span class="serif">{i}</span><div style="font-size:'
                            f'{size_for(v, SANS, 52, 760)}px">{e(v)}</div></div>' for i, v in enumerate(values, 1))
            return intro(entry.get("intro")) + steps, 0
        if kind == "noms":
            return intro(entry.get("intro")) + items([str(v) for v in entry["noms"]][:3], 180) + sub(entry.get("sous")), 0
        if kind == "barre":
            struck = "".join(f'<div class="pop serif algo" style="font-size:{size_for(str(v), SERIF, 230)}px">{e(v)}<i class="strike"></i></div>'
                             for v in entry["noms"][:2])
            return intro(entry.get("intro")) + struck + sub(entry.get("sous")), 0
        if kind == "valide":
            return drawing("M12 55 L40 82 L90 22") + line(entry["ligne"]) + accent(entry["accent"]), 0
        if kind == "alerte":
            return drawing("M50 12 L90 84 L10 84 Z M50 40 L50 58 M50 71 L50 72") + line(entry["ligne"]) + accent(entry["accent"]), 0
    except (KeyError, TypeError, ValueError):
        print(f"::warning::scène incomplète, phrase affichée : {text[:60]}", flush=True)
    return sentence(text), 0
