"""Conservative Chinese recommendation cues for paired observations only.

Each answer counts once per metric. A name needs its own nearby cue, or an
explicitly coordinated list. Ambiguity is not evidence of endorsement.
"""

import re
from collections.abc import Iterable
from unicodedata import normalize

SCORING_VERSION = "paired-mentions-zh-v1"

_URL = re.compile(r"https?://[^\s<>）)\]，。！？；、]+", re.I)
_CITATION = re.compile(r"\[(?:ref_)?\d+\]")
_SENTENCE = re.compile(r"[^。!?;\n]+[。!?;\n]?")
_CLAUSE = re.compile(r"[,]|(?=但是|不过|然而|而是|而非|反而)")
_QUESTION = re.compile(r"\?|(?:吗|么|呢)[。!;\s]*$|是否|能否|会不会|要不要|为什么推荐")
_LIST = re.compile(r"\s*(?:、|和|与|以及|及|或|或者)\s*")
_START = re.compile(r"(?:推荐|首选|优先考虑|建议选择|可以考虑|建议去)(?:选择|购买|去|选|试试|考虑|一下)?[:\s]*$")
_END = re.compile(r"^(?:都|均|也|更|很|最|非常|比较|强烈|我|个人|是|我的)*"
                  r"(?:首选|值得(?:去|推荐|一试|考虑|购买|入手)|可以考虑|推荐)[。.!;\s]*$")
_NEGATOR = r"不(?!错|妨)|没|无法|无从|无意|(?<!特)别|非(?!常)|未|难以|拒绝|勿"
_BLOCK = re.compile(_NEGATOR + r"|避免|谨慎|慎重|存疑")
_NEGATIVE = re.compile(r"(?:" + _NEGATOR + r").{0,8}(?:推荐|建议|首选|值得|考虑|去|选)"
                       r"|避雷|踩雷|差评|慎选|不要去|别选")
_COMPARISON = re.compile(r"(?:比|较之|优于|胜过|胜于|逊于|不及|不如)\s*$")
_DECORATION = str.maketrans("", "", "*“”「」『』【】<>\"[]")


def _fold(text: str) -> str:
    return normalize("NFKC", text).casefold()


def _names(names: Iterable[str]) -> set[str]:
    folded = (_fold(name).strip() for name in names)
    return {n for n in folded if len(n) >= 2 or (n.isascii() and n.isalnum())}


def _pattern(names: set[str]) -> re.Pattern:
    # Longer names win across both roles, including when a rival contains a
    # target alias. Keep ASCII model names distinct, e.g. M650 and M650L.
    def boundary(name):
        left = r"(?<![a-z0-9_])" if name[0].isascii() and name[0].isalnum() else ""
        right = r"(?![a-z0-9_])" if name[-1].isascii() and name[-1].isalnum() else ""
        return left + re.escape(name) + right

    options = (boundary(name) for name in sorted(names, key=lambda n: (-len(n), n)))
    return re.compile("|".join(options) or r"(?!)")


def contains_name(text: str, names: Iterable[str]) -> bool:
    """For prompt screening, even a name in a URL can seed the answer."""
    return bool(_pattern(_names(names)).search(_fold(text)))


def _groups(clause, pattern):
    """Only share a cue across explicit lists such as '推荐甲店和乙店'."""
    groups = []
    for hit in pattern.finditer(clause):
        if groups and _LIST.fullmatch(clause[groups[-1][-1].end():hit.start()]):
            groups[-1].append(hit)
        else:
            groups.append([hit])
    return groups


def _stance(left: str, right: str) -> int:
    """1 for a local endorsement, -1 for a veto, 0 for mention only."""
    if _NEGATIVE.search(left) or _NEGATIVE.search(right):
        return -1
    if _BLOCK.search(left) or _BLOCK.search(right) or _COMPARISON.search(left):
        return 0
    return int(bool(_START.search(left) or _END.fullmatch(right)))


def score_mentions(text: str, aliases: Iterable[str], competitors: Iterable[str]) -> dict[str, bool]:
    targets, rivals = _names(aliases), _names(competitors)
    shared = targets & rivals
    pattern = _pattern(targets | rivals)
    # Omit link destinations and citation numbers, but retain visible link text.
    body = _CITATION.sub(" ", _fold(_URL.sub(" ", text))).translate(_DECORATION)
    seen, positive, negative = set(), set(), set()
    for match in _SENTENCE.finditer(body):
        sentence = match[0].strip()
        question = _QUESTION.search(sentence)
        for clause in _CLAUSE.split(sentence):
            groups = _groups(clause, pattern)
            previous = 0
            for i, group in enumerate(groups):
                names = {hit[0] for hit in group}
                seen.update(names)
                left = clause[previous:group[0].start()].strip()
                previous = group[-1].end()
                # A cue between distinct names belongs only to the next one.
                right = clause[previous:].strip() if i == len(groups) - 1 else ""
                stance = 0 if question else _stance(left, right)
                if stance > 0:
                    positive.update(names - shared)
                elif stance < 0:
                    negative.update(names - shared)
    # All target aliases denote one merchant. A veto for one rival must not
    # disqualify unrelated rivals. Never assign a shared alias a recommendation.
    return {
        "mention": bool(seen & targets),
        "recommend": bool(positive & targets) and not bool(negative & targets),
        "competitor": bool((positive - negative) & rivals),
    }
