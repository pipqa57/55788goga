"""Движок оценки выгодности: нормализация моделей, фильтры, скоринг.

Модуль не делает сетевых вызовов и не знает про Telegram — это чистые
функции + один класс :class:`DealAnalyzer`, который вызывается воркером.
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from app.models import (
    AvitoItem,
    DealEvaluation,
    DealStatus,
    ModelInfo,
    SearchTask,
    UserSettings,
    format_price,
    format_storage,
)
from app.utils.logging import get_logger

log = get_logger(__name__)

# --------------------------------------------------------------------------- #
#                        Словари и стоп-слова (дефолт)                        #
# --------------------------------------------------------------------------- #

DAMAGE_STOP_WORDS: Final[tuple[str, ...]] = (
    "на запчасти",
    "запчасти",
    "под восстановление",
    "восстановленный",
    "refurbished",
    "не включается",
    "не работает",
    "разбит",
    "разбитый",
    "трещина",
    "треснул",
    "icloud",
    "айклауд",
    "заблокирован",
    "mdm",
    "байпас",
    "bypass",
    "копия",
    "реплика",
    "демо",
    "фейк",
    "fake",
    "r-sim",
    "rsim",
    "нет face id",
    "не работает true tone",
    "true tone",
    "неоригинал",
    "не оригинал",
    "дисплей менялся",
    "менялся экран",
    "менялся дисплей",
    "менялся аккумулятор",
)

ACCESSORY_STOP_WORDS: Final[tuple[str, ...]] = (
    "чехол",
    "стекло",
    "защитное стекло",
    "коробка от",
    "пустая коробка",
    "зарядка",
    "зарядное устройство",
    "кабель",
    "адаптер",
    "наушники",
    "пленка",
    "плёнка",
    "бампер",
    "держатель",
    "попсокет",
    "наклейка",
    "ремешок",
    "брелок",
    "запчасть",
    "донор",
)

SERVICE_STOP_WORDS: Final[tuple[str, ...]] = (
    "ремонт",
    "выкуп",
    "скупка",
    "обмен",
    "barter",
    "trade-in",
    "трейд-ин",
)

DEFAULT_STOP_WORDS: Final[tuple[str, ...]] = (
    DAMAGE_STOP_WORDS + ACCESSORY_STOP_WORDS + SERVICE_STOP_WORDS
)

#: Слова, которые по умолчанию проверяются только в заголовке.
#: Это важно: «в подарок чехол» в описании — не повод отбрасывать iPhone.
TITLE_ONLY_STOP_WORDS: Final[frozenset[str]] = frozenset(ACCESSORY_STOP_WORDS)

#: Отрицания, снимающие стоп-слово: «без ремонта», «не разбит», «нет сколов».
NEGATIONS: Final[frozenset[str]] = frozenset(
    {"без", "не", "нет", "никаких", "отсутствует", "отсутствуют"}
)

#: Слова, после которых стоп-слово «ремонт» не считается отрицанием.
NEGATION_TAIL: Final[frozenset[str]] = frozenset(
    {"было", "был", "была", "были", "требуется", "требовался", "нужен", "нужна"}
)

PUNCT_RE: Final[re.Pattern[str]] = re.compile(r"[^\w\s]+", flags=re.UNICODE)
SPACES_RE: Final[re.Pattern[str]] = re.compile(r"\s+", flags=re.UNICODE)

CYRILLIC_TO_LATIN_HINTS: Final[dict[str, str]] = {
    "айфон": "iphone",
    "ифон": "iphone",
    "эпл": "apple",
    "про": "pro",
    "плюс": "plus",
    "макс": "max",
    "мини": "mini",
    "тб": "tb",
    "гб": "gb",
    "тб.": "tb",
}

# --------------------------------------------------------------------------- #
#                          Нормализация текста                               #
# --------------------------------------------------------------------------- #


def normalize_text(value: str) -> str:
    """Приводит текст к нижнему регистру и нормализует пробелы/знаки.

    * ``ё`` -> ``е``; ``—``/``–`` -> пробел;
    * кириллические «айфон/про/макс/гб/тб» -> латиница (для модели);
    * пунктуация вырезается, лишние пробелы схлопываются.
    """

    if not value:
        return ""
    text = value.lower().replace("ё", "е")
    text = text.replace("\u00a0", " ").replace("—", " ").replace("–", " ")
    text = PUNCT_RE.sub(" ", text)
    text = SPACES_RE.sub(" ", text).strip()
    for src, dst in CYRILLIC_TO_LATIN_HINTS.items():
        text = re.sub(rf"(?<!\w){re.escape(src)}(?!\w)", dst, text)
    return text


# --------------------------------------------------------------------------- #
#                             Модели iPhone                                  #
# --------------------------------------------------------------------------- #

#: Базовые токены, отсортированы так, чтобы длинные совпадали первыми.
_BASE_TOKENS: Final[tuple[str, ...]] = (
    "16e",
    "16",
    "15",
    "14",
    "13",
    "12",
    "11",
    "xs",
    "xr",
    "x",
    "se",
    "8s",
    "8",
    "7s",
    "7",
    "6s",
    "6",
    "5s",
    "5c",
    "5",
    "4s",
    "4",
)

_BASE_RE: Final[re.Pattern[str]] = re.compile(
    r"(?<![\w])(?:iphone|apple|ip)\s*"
    r"(?P<base>" + "|".join(re.escape(t) for t in _BASE_TOKENS) + r")(?![\w])",
    flags=re.UNICODE,
)

#: Отдельный заход для случаев, когда «iphone» не упомянут, но модель очевидна
#: («13 pro max 256», «xr 64», «se 2020»). Одиночные номера без модификатора
#: принимаются только при наличии слова iphone/apple в тексте.
_LOOSE_BASE_RE: Final[re.Pattern[str]] = re.compile(
    r"(?<![\w])(?P<base>1[1-6]\s*(?:pro\s*max|pro|plus|mini)|xs\s*max|xs|xr|se(?:\s*20(?:16|20|22))?|1[1-6])"
    r"(?![\w])",
    flags=re.UNICODE,
)

#: Другие бренды: если они есть в тексте, одиночное число не считаем iPhone.
FOREIGN_BRANDS: Final[tuple[str, ...]] = (
    "xiaomi",
    "xiomi",
    "ксиоми",
    "сяоми",
    "redmi",
    "редми",
    "poco",
    "samsung",
    "самсунг",
    "galaxy",
    "honor",
    "хуавей",
    "huawei",
    "pixel",
    "oneplus",
    "realme",
    "oppo",
    "vivo",
    "nokia",
    "meizu",
    "nothing",
    "tecno",
    "infinix",
)

APPLE_HINTS: Final[tuple[str, ...]] = ("iphone", "айфон", "ифон", "apple", "эпл", "ip ")

_MODIFIERS_SEQ: Final[tuple[tuple[str, ...], ...]] = (
    ("pro", "max"),
    ("pro",),
    ("max",),
    ("plus",),
    ("mini",),
    ("e",),
    ("c",),
)

_STORAGE_RE: Final[re.Pattern[str]] = re.compile(
    r"(?<![\w])(?P<value>32|64|128|256|512|1024|1)\s*(?P<unit>gb|g|tb|t)?(?![\w])",
    flags=re.UNICODE,
)

_GB_RE: Final[re.Pattern[str]] = re.compile(r"^\d{2,5}$")

#: Все реальные модели Apple (ключ — каноническое название в нижнем регистре).
VALID_MODELS: Final[frozenset[str]] = frozenset(
    {
        "iphone 4",
        "iphone 4s",
        "iphone 5",
        "iphone 5s",
        "iphone 5c",
        "iphone 6",
        "iphone 6 plus",
        "iphone 6s",
        "iphone 6s plus",
        "iphone 7",
        "iphone 7 plus",
        "iphone 8",
        "iphone 8 plus",
        "iphone se",
        "iphone se 2016",
        "iphone se 2020",
        "iphone se 2022",
        "iphone x",
        "iphone xr",
        "iphone xs",
        "iphone xs max",
        "iphone 11",
        "iphone 11 pro",
        "iphone 11 pro max",
        "iphone 12 mini",
        "iphone 12",
        "iphone 12 pro",
        "iphone 12 pro max",
        "iphone 13 mini",
        "iphone 13",
        "iphone 13 pro",
        "iphone 13 pro max",
        "iphone 14",
        "iphone 14 plus",
        "iphone 14 pro",
        "iphone 14 pro max",
        "iphone 15",
        "iphone 15 plus",
        "iphone 15 pro",
        "iphone 15 pro max",
        "iphone 16e",
        "iphone 16",
        "iphone 16 plus",
        "iphone 16 pro",
        "iphone 16 pro max",
    }
)

_MODEL_DISPLAY: Final[dict[str, str]] = {
    "xs": "XS",
    "xs max": "XS Max",
    "xr": "XR",
    "x": "X",
    "se": "SE",
    "se 2016": "SE (2016)",
    "se 2020": "SE (2020)",
    "se 2022": "SE (2022)",
    "16e": "16e",
}


def _display_model(base: str) -> str:
    """``13 pro max`` -> ``iPhone 13 Pro Max``."""

    if base in _MODEL_DISPLAY:
        return f"iPhone {_MODEL_DISPLAY[base]}"
    parts = base.split()
    rendered = [parts[0]]
    for part in parts[1:]:
        rendered.append(
            {"pro": "Pro", "max": "Max", "plus": "Plus", "mini": "Mini"}.get(part, part.title())
        )
    return "iPhone " + " ".join(rendered)


def _base_key(base: str) -> str:
    return f"iphone {base}".lower()


def _pick_valid_model(base: str) -> str | None:
    """Отбрасывает несуществующие комбинации (например, «iPhone 13 plus»)."""

    candidate = base
    if _base_key(candidate) in VALID_MODELS:
        return candidate
    tokens = candidate.split()
    while len(tokens) > 1:
        tokens.pop()
        candidate = " ".join(tokens)
        if _base_key(candidate) in VALID_MODELS:
            return candidate
    return None


def _read_modifiers(tail: str) -> str:
    """Читает ``pro max | pro | max | plus | mini`` из начала хвоста."""

    tokens = tail.split()[:2]
    for sequence in _MODIFIERS_SEQ:
        if tuple(tokens[: len(sequence)]) == sequence:
            return " ".join(sequence)
    return ""


#: «Паспортные» объёмы памяти iPhone.
STORAGE_VALUES: Final[frozenset[int]] = frozenset({16, 32, 64, 128, 256, 512, 1024})

_SE_SIZE_RE: Final[re.Pattern[str]] = re.compile(
    r"\bse\s*(?P<year>20(?:16|20|22))\b", flags=re.UNICODE
)


def _extract_storage(text: str) -> int | None:
    """Ищет объём памяти: 32/64/128/256/512 ГБ и 1/2 ТБ (=1024/2048).

    Числа, которые являются частью модели/года выпуска (``se 2020``,
    ``iphone 13``), памятью не считаются: они отрезаются из текста заранее.
    """

    masked = _SE_SIZE_RE.sub(lambda m: " " * len(m.group(0)), text)
    masked = re.sub(r"20(?:16|20|22)", lambda m: " " * len(m.group(0)), masked)

    for match in _STORAGE_RE.finditer(masked):
        raw = match.group("value")
        unit = match.group("unit")
        try:
            number = int(raw)
        except ValueError:
            continue
        if unit in {"tb", "t"}:
            if number in {1, 2}:
                return number * 1024
            continue
        if unit in {"gb", "g"}:
            if number in STORAGE_VALUES:
                return number
            continue
        # Без единицы измерения принимаем только «паспортные» объёмы.
        if number in STORAGE_VALUES:
            return number
    return None


def _has_apple_hint(text: str) -> bool:
    return any(hint in f" {text} " for hint in APPLE_HINTS)


def _has_foreign_brand(text: str) -> bool:
    return any(brand in f" {text} " for brand in FOREIGN_BRANDS)


def _check_storage_range(base: str, storage: int | None) -> int | None:
    """Отбрасывает невозможные объёмы (``iPhone 5 256``, ``iPhone 15 32``)."""

    if storage is None:
        return None
    generation = _generation_of(base)
    if generation is None:
        return storage
    if generation <= 5 and storage > 64:
        return None
    if generation <= 6 and storage > 128:
        return None
    if generation == 7 and storage > 256:
        return None
    if generation == 8 and storage > 256:
        return None
    if generation == 11 and storage > 512:
        return None
    if 13 <= generation <= 16 and storage < 64:
        return None
    if 12 <= generation <= 16 and storage == 2048 and generation < 15:
        return None
    return storage


def _generation_of(base: str) -> int | None:
    tokens = base.split()
    if base.startswith("se"):
        year = tokens[1] if len(tokens) > 1 else ""
        return {"2016": 9, "2020": 10, "2022": 11}.get(year)
    if base.startswith("xs") or base.startswith("xr"):
        return 10
    if base == "x":
        return 10
    for token in tokens:
        if token.isdigit():
            return int(token)
    return None


def _remove_spans(text: str, spans: Sequence[tuple[int, int]]) -> str:
    chars = list(text)
    for start, end in spans:
        for index in range(max(0, start), min(len(chars), end)):
            chars[index] = " "
    return "".join(chars)


def parse_model(raw_text: str) -> ModelInfo | None:
    """Распознаёт модель iPhone и объём памяти в произвольном тексте.

    ``"iPhone 13 Pro Max 256GB, идеал"`` ->
    ``ModelInfo(key='iphone 13 pro max 256', name='iPhone 13 Pro Max',
    storage_gb=256, generation=13, modifiers=('pro', 'max'))``

    Памятью не считаются числа модели/года релиза (``se 2020``, ``iphone 13``).
    """

    if not raw_text:
        return None
    text = normalize_text(raw_text)
    base: str | None = None
    spans: list[tuple[int, int]] = []
    tail = ""

    match = _BASE_RE.search(text)
    if match:
        candidate = match.group("base")
        tail = text[match.end() : match.end() + 24]
        modifier = _read_modifiers(tail)
        with_modifier = f"{candidate} {modifier}".strip() if modifier else candidate
        base = _pick_valid_model(with_modifier) or _pick_valid_model(candidate)
        if base is not None:
            spans.append((match.start("base"), match.end()))
            consumed = len(base.split()) - 1
            cursor = match.end()
            for _ in range(max(0, consumed)):
                piece = re.match(r"\s*\w+", text[cursor:])
                if not piece:
                    break
                cursor += piece.end()
            spans.append((match.end("base"), cursor))

            # iPhone SE 2020 / SE 2022 — год выпуска часть названия модели.
            if base == "se":
                year_match = re.match(r"\s*(?P<year>20(?:16|20|22))(?!\w)", text[cursor:])
                if year_match:
                    base = f"se {year_match.group('year')}"
                    spans.append((cursor, cursor + year_match.end()))

    if base is None:
        loose = _LOOSE_BASE_RE.search(text)
        if loose:
            direct = re.sub(r"\s+", " ", loose.group("base")).strip()
            if " " not in direct and not _has_apple_hint(text):
                if _has_foreign_brand(text):
                    return None
                # Одиночное «13» без «iphone» принимаем только вне контекста чужих брендов.
                if not re.match(r"^(1[1-6]|xr|xs|se)$", direct):
                    return None
            base = _pick_valid_model(direct)
            if base is None and " " in direct:
                base = _pick_valid_model(direct.split()[0])
            if base is not None:
                spans.append((loose.start(), loose.end()))
                tail = text[loose.end() : loose.end() + 24]

    if base is None:
        return None

    storage = _check_storage_range(base, _extract_storage(_remove_spans(text, spans)))

    generation = _generation_of(base)
    parts = base.split()
    modifiers = tuple(parts[1:])
    key_parts = [f"iphone {base}"]
    if storage is not None:
        key_parts.append(str(storage))
    key = " ".join(key_parts).lower()

    return ModelInfo(
        key=key,
        name=_display_model(base),
        storage_gb=storage,
        generation=generation,
        modifiers=modifiers,
    )


def normalize_model_key(raw_text: str) -> str:
    """Нормализует ключ правила: ``"13 128"`` -> ``"iphone 13 128"``.

    Если память не указана — ключ будет ``"iphone 13"`` (правило на все объёмы).
    """

    info = parse_model(raw_text)
    if info is None:
        return ""
    return info.key


def model_without_storage(model_key: str) -> str:
    """``"iphone 13 128"`` -> ``"iphone 13"``."""

    tokens = model_key.split()
    if (
        tokens
        and tokens[-1].isdigit()
        and len(tokens[-1]) <= 4
        and tokens[-1] not in {"2016", "2020", "2022"}
    ):
        return " ".join(tokens[:-1])
    return model_key


def format_model_key(model_key: str) -> str:
    """``"iphone 13 pro max 256"`` -> ``"iPhone 13 Pro Max 256 ГБ"``."""

    tokens = model_key.split()
    storage: int | None = None
    if tokens and tokens[-1].isdigit() and tokens[-1] not in {"2016", "2020", "2022"}:
        storage = int(tokens[-1])
        tokens = tokens[:-1]
    info = parse_model(" ".join(tokens))
    name = info.name if info else " ".join(tokens).title()
    if storage is None:
        return name
    return f"{name} {format_storage(storage)}"


# --------------------------------------------------------------------------- #
#                      Пользовательский ввод правил цен                      #
# --------------------------------------------------------------------------- #


def _parse_amount(raw_number: str) -> int | None:
    """Разбирает «38000», «38 000», «38.000», «38,5к», «38 тыс».

    :return: сумма в рублях или ``None``, если формат не распознан.
    """

    token = raw_number.strip().lower().replace("\u00a0", " ")
    multiplier = 1
    suffix = re.search(r"(тыс\.?|к|k)$", token)
    if suffix:
        multiplier = 1_000
        token = token[: suffix.start()].strip()
    compact = re.sub(r"[\s.]", "", token)
    if "," in compact:
        head, _, tail = compact.partition(",")
        if len(tail) == 3:
            compact = head + tail
        elif len(tail) in {1, 2}:
            return int(round(float(f"{head}.{tail}") * multiplier))
        else:
            compact = head + tail
    if not compact.isdigit():
        return None
    return int(compact) * multiplier


#: Цена в конце строки: «38000», «38 000», «38.000», «38к».
_TAIL_PRICE_RE: Final[re.Pattern[str]] = re.compile(
    r"(?P<price>(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d+(?:[.,]\d+)?)\s*(?:тыс\.?|к|k)?)\s*$",
    flags=re.UNICODE,
)

_CURRENCY_NOISE_RE: Final[re.Pattern[str]] = re.compile(
    r"(рублей|рубля|руб\.?|р\.|₽|rub|rur|\bдо\b)", flags=re.UNICODE
)


def parse_price_rule_input(raw_text: str) -> tuple[str, int]:
    """Разбирает строку вида ``"13 128 38000"`` / ``"iPhone 13 Pro Max 256 — 65 000"``.

    :return: ``(model_key, max_price)``
    :raises ValueError: если модель или цена не распознаны.
    """

    cleaned = (raw_text or "").strip()
    if not cleaned:
        raise ValueError("Пустая строка")
    text = cleaned.lower().replace("—", " ").replace("–", " ").replace("\u00a0", " ")
    text = _CURRENCY_NOISE_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()

    model_part = text
    price: int | None = None

    # Вариант 1: явный разделитель «модель = цена» / «модель > цена».
    if "=" in text or ">" in text:
        separator = "=" if "=" in text else ">"
        left, _, right = text.partition(separator)
        amount = _parse_amount(right)
        if amount is not None and amount >= 500:
            model_part, price = left, amount

    # Вариант 2: цена — число в конце строки.
    if price is None:
        tail = _TAIL_PRICE_RE.search(text)
        if tail is not None:
            amount = _parse_amount(tail.group("price"))
            if amount is not None:
                price = amount
                model_part = text[: tail.start()]

    # Вариант 3: цена — последнее число, не являющееся объёмом памяти/годом.
    if price is None:
        for match in reversed(list(re.finditer(r"\d+(?:[.,]\d+)?", text))):
            amount = _parse_amount(match.group(0))
            if amount is None:
                continue
            if amount in STORAGE_VALUES or amount in {2016, 2020, 2022}:
                continue
            if amount < 500:
                continue
            price = amount
            model_part = text[: match.start()]
            break

    if price is None or price < 500:
        raise ValueError("Не нашёл цену: укажи число больше 500, например «13 128 38000»")
    if price > 10_000_000:
        raise ValueError("Слишком большая цена — проверь формат")

    model_part = model_part.strip(" -—–,;:")
    info = parse_model(model_part)
    if info is None:
        raise ValueError("Не распознал модель. Пример: «13 128 38000» или «15 pro max 256 95000»")

    return info.key, price


# --------------------------------------------------------------------------- #
#                              Стоп-слова                                    #
# --------------------------------------------------------------------------- #


@dataclass(slots=True, frozen=True)
class StopWordHit:
    """Найденное стоп-слово."""

    word: str
    scope: str  # "title" | "text"

    def describe(self) -> str:
        place = "заголовке" if self.scope == "title" else "тексте"
        return f"стоп-слово «{self.word}» в {place}"


def _negated(text: str, position: int) -> bool:
    """Проверяет отрицание перед найденным словом («без ремонта», «не битый»)."""

    if position <= 0:
        return False
    prefix = text[:position].split()
    window = prefix[-3:]
    for index, token in enumerate(window):
        if token not in NEGATIONS:
            continue
        after = window[index + 1 :]
        return not (after and after[0] in NEGATION_TAIL)
    return False


class StopWordMatcher:
    """Проверяет объявление на стоп-слова с учётом области и отрицаний."""

    def __init__(self, words: Iterable[str]) -> None:
        prepared: list[tuple[str, str]] = []
        seen: set[str] = set()
        for raw in words:
            normalized = normalize_text(str(raw))
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            scope = "title" if normalized in TITLE_ONLY_STOP_WORDS else "text"
            prepared.append((normalized, scope))
        # Длинные фразы проверяем первыми, чтобы «коробка от» срабатывала раньше «коробка».
        prepared.sort(key=lambda item: len(item[0]), reverse=True)
        self._words: tuple[tuple[str, str], ...] = tuple(prepared)

    @property
    def words(self) -> tuple[str, ...]:
        return tuple(word for word, _ in self._words)

    def find(self, item: AvitoItem) -> StopWordHit | None:
        title = normalize_text(item.title)
        full = normalize_text(item.searchable_text)
        for word, scope in self._words:
            haystack = title if scope == "title" else full
            needle = f" {word} "
            padded = f" {haystack} "
            start = 0
            while True:
                index = padded.find(needle, start)
                if index < 0:
                    break
                if not _negated(padded, index + 1):
                    return StopWordHit(word=word, scope=scope)
                start = index + 1
        return None


# --------------------------------------------------------------------------- #
#                            Медианы рынка                                   #
# --------------------------------------------------------------------------- #


def compute_median(prices: Sequence[int]) -> int | None:
    """Медиана цен (int, округление вниз), ``None`` если данных мало."""

    cleaned = [int(price) for price in prices if price and price > 0]
    if len(cleaned) < 3:
        return None
    return int(statistics.median(cleaned))


def compute_model_medians(items: Iterable[AvitoItem]) -> dict[str, int]:
    """Медиана по каждой распознанной модели среди текущей выдачи."""

    buckets: dict[str, list[int]] = {}
    for item in items:
        if not item.has_price or item.price is None:
            continue
        info = parse_model(f"{item.title} {item.description}")
        if info is None:
            continue
        buckets.setdefault(
            model_without_storage(info.key) if info.storage_gb is None else info.key, []
        ).append(item.price)
    medians: dict[str, int] = {}
    for key, prices in buckets.items():
        median = compute_median(prices)
        if median is not None:
            medians[key] = median
    return medians


def lookup_rule_price(rules: Mapping[str, int], model_key: str | None) -> int | None:
    """Ищет лимит цены по ключу модели.

    Приоритет: точный ключ (модель + память) -> ключ без памяти ->
    ближайшая меньшая память той же модели.
    """

    if not model_key:
        return None
    if model_key in rules:
        return rules[model_key]
    base = model_without_storage(model_key)
    if base in rules:
        return rules[base]

    tokens = model_key.split()
    if not tokens or not tokens[-1].isdigit():
        return None
    storage = int(tokens[-1])
    candidates: list[tuple[int, int]] = []
    for key, price in rules.items():
        if model_without_storage(key) != base:
            continue
        key_tokens = key.split()
        if not key_tokens or not key_tokens[-1].isdigit():
            continue
        other = int(key_tokens[-1])
        if other == storage:
            return price
        if other < storage:
            candidates.append((other, price))
    if candidates:
        return max(candidates, key=lambda pair: pair[0])[1]
    return None


# --------------------------------------------------------------------------- #
#                              Анализатор                                    #
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class AnalyzerContext:
    """Все «пользовательские» настройки, влияющие на решение."""

    stop_words: tuple[str, ...] = DEFAULT_STOP_WORDS
    min_rating: float | None = None
    rules: dict[str, int] = field(default_factory=dict)
    blacklisted_models: frozenset[str] = frozenset()
    blacklisted_sellers: frozenset[str] = frozenset()
    price_drop_threshold_pct: float = 5.0

    @classmethod
    def from_settings(
        cls,
        settings: UserSettings,
        rules: Mapping[str, int] | None = None,
        blacklist_models: Iterable[str] = (),
        blacklist_sellers: Iterable[str] = (),
        price_drop_threshold_pct: float = 5.0,
    ) -> AnalyzerContext:
        return cls(
            stop_words=tuple(settings.stop_words) if settings.stop_words else DEFAULT_STOP_WORDS,
            min_rating=settings.min_rating,
            rules=dict(rules or {}),
            blacklisted_models=frozenset(key.lower() for key in blacklist_models),
            blacklisted_sellers=frozenset(key.lower() for key in blacklist_sellers),
            price_drop_threshold_pct=price_drop_threshold_pct,
        )


class DealAnalyzer:
    """Решает, является ли объявление выгодным по правилам поиска."""

    def __init__(self, context: AnalyzerContext) -> None:
        self.context = context
        self._matcher = StopWordMatcher(context.stop_words)

    # ------------------------------------------------------------------ #
    def _seller_rating_ok(self, item: AvitoItem, threshold: float | None) -> bool:
        if threshold is None:
            return True
        if item.seller_rating is None:
            # Нет рейтинга — не отбрасываем: у новых частников его ещё нет.
            return True
        return item.seller_rating + 1e-9 >= threshold

    def _price_reasons(
        self,
        price: int,
        task: SearchTask,
        rule_price: int | None,
        market_median: int | None,
    ) -> list[str]:
        reasons: list[str] = []
        if task.max_price is not None and price <= task.max_price:
            diff = task.max_price - price
            pct = (diff / task.max_price * 100.0) if task.max_price else 0.0
            reasons.append(
                f"ниже лимита {format_price(task.max_price)} на {format_price(diff)} ({pct:.1f}%)"
            )
        if rule_price is not None and price <= rule_price:
            diff = rule_price - price
            pct = (diff / rule_price * 100.0) if rule_price else 0.0
            reasons.append(
                f"дешевле лимита модели {format_price(rule_price)} на {format_price(diff)} ({pct:.1f}%)"
            )
        if market_median is not None and market_median > 0:
            discount = (market_median - price) / market_median * 100.0
            if discount >= task.discount_pct > 0:
                reasons.append(
                    f"на {discount:.1f}% ниже медианы рынка ({format_price(market_median)})"
                )
        return reasons

    # ------------------------------------------------------------------ #
    def evaluate(
        self,
        item: AvitoItem,
        task: SearchTask,
        *,
        market_median: int | None = None,
        previous_price: int | None = None,
        initial_run: bool = False,
    ) -> DealEvaluation:
        """Оценивает одно объявление.

        :param market_median: медиана цен текущей выдачи (модель или весь поиск).
        :param previous_price: цена, которую бот видел ранее (для отслеживания падения).
        :param initial_run: ``True`` на первом прогоне поиска — отключает
            проверку «новое/подешевело», но фильтры и ценовые условия работают.
        """

        info = parse_model(f"{item.title} {item.description}")
        model_key = info.key if info else None

        evaluation = DealEvaluation(
            item=item,
            status=DealStatus.NOT_INITIALIZED,
            is_deal=False,
            model_key=model_key,
            model_name=info.name if info else None,
            storage_gb=info.storage_gb if info else None,
            market_median=market_median,
            previous_price=previous_price,
            is_new=previous_price is None,
        )

        # 1. Цена
        if not item.has_price:
            evaluation.status = DealStatus.NO_PRICE
            evaluation.reason = "цена не указана"
            return evaluation
        price = int(item.price or 0)

        # 2. ЧС по модели/продавцу
        seller_key = (item.seller_id or "").lower()
        if model_key and model_key.lower() in self.context.blacklisted_models:
            evaluation.status = DealStatus.BLACKLISTED
            evaluation.reason = "модель в чёрном списке"
            return evaluation
        if model_key and model_without_storage(model_key) in self.context.blacklisted_models:
            evaluation.status = DealStatus.BLACKLISTED
            evaluation.reason = "модель в чёрном списке"
            return evaluation
        if seller_key and seller_key in self.context.blacklisted_sellers:
            evaluation.status = DealStatus.BLACKLISTED
            evaluation.reason = "продавец в чёрном списке"
            return evaluation

        # 3. Стоп-слова и аксессуары
        hit = self._matcher.find(item)
        if hit is not None:
            evaluation.status = (
                DealStatus.ACCESSORY if hit.scope == "title" else DealStatus.STOP_WORD
            )
            evaluation.reason = hit.describe()
            return evaluation

        # 4. Продавец: рейтинг и тип
        threshold = task.min_rating if task.min_rating is not None else self.context.min_rating
        if not self._seller_rating_ok(item, threshold):
            evaluation.status = DealStatus.SELLER_RATING
            evaluation.reason = f"рейтинг {item.seller_rating} ниже {threshold}"
            return evaluation
        if task.only_private and not item.is_private:
            evaluation.status = DealStatus.SELLER_TYPE
            evaluation.reason = "продавец — компания"
            return evaluation

        # 5. Что изменилось
        price_drop_pct: float | None = None
        if previous_price is not None and previous_price > 0:
            price_drop_pct = (previous_price - price) / previous_price * 100.0
            evaluation.price_drop_pct = round(price_drop_pct, 2)
            if not initial_run and price_drop_pct < self.context.price_drop_threshold_pct:
                evaluation.status = DealStatus.PRICE_DROP_TOO_SMALL
                evaluation.discount_pct = self._discount_vs_median(price, market_median)
                evaluation.reason = (
                    f"цена не изменилась или упала всего на {price_drop_pct:.1f}% "
                    f"(порог {self.context.price_drop_threshold_pct:.0f}%)"
                )
                return evaluation

        # 6. Ценовые условия
        rule_price = lookup_rule_price(self.context.rules, model_key)
        evaluation.matched_rule_price = rule_price
        reasons = self._price_reasons(price, task, rule_price, market_median)
        discount = self._discount_vs_median(price, market_median)
        evaluation.discount_pct = discount

        if not reasons:
            evaluation.status = DealStatus.PRICE_TOO_HIGH
            parts = ["цена выше всех ориентиров"]
            if task.max_price is not None:
                parts.append(f"лимит поиска {format_price(task.max_price)}")
            if rule_price is not None:
                parts.append(f"лимит модели {format_price(rule_price)}")
            if market_median is not None and task.discount_pct > 0:
                parts.append(
                    f"медиана {format_price(market_median)} (нужно ≥{task.discount_pct:.0f}% ниже)"
                )
            evaluation.reason = "; ".join(parts)
            return evaluation

        if price_drop_pct is not None and price_drop_pct > 0:
            reasons.append(
                f"цена упала на {price_drop_pct:.1f}% (было {format_price(previous_price)})"
            )

        evaluation.status = DealStatus.NOT_INITIALIZED if initial_run else DealStatus.DEAL
        evaluation.is_deal = True
        evaluation.reason = " · ".join(reasons)
        return evaluation

    # ------------------------------------------------------------------ #
    @staticmethod
    def _discount_vs_median(price: int, market_median: int | None) -> float | None:
        if not market_median or market_median <= 0:
            return None
        return round((market_median - price) / market_median * 100.0, 2)

    # ------------------------------------------------------------------ #
    def evaluate_many(
        self,
        items: Sequence[AvitoItem],
        task: SearchTask,
        seen_prices: Mapping[str, int],
        *,
        initial_run: bool,
    ) -> list[DealEvaluation]:
        """Оценивает пачку объявлений с учётом медиан по моделям."""

        model_medians = compute_model_medians(items)
        overall_median = compute_median([item.price for item in items if item.price])
        results: list[DealEvaluation] = []
        for item in items:
            info_key = None
            info = parse_model(f"{item.title} {item.description}")
            if info is not None:
                info_key = info.key
            median = None
            if info_key is not None:
                median = model_medians.get(info_key)
                if median is None and info is not None and info.storage_gb is not None:
                    median = model_medians.get(model_without_storage(info_key))
            if median is None:
                median = overall_median
            results.append(
                self.evaluate(
                    item,
                    task,
                    market_median=median,
                    previous_price=seen_prices.get(item.item_id),
                    initial_run=initial_run,
                )
            )
        return results


def rank_deals(evaluations: Iterable[DealEvaluation]) -> list[DealEvaluation]:
    """Сортирует выгодные предложения: сначала самый большой дисконт."""

    deals = [evaluation for evaluation in evaluations if evaluation.is_deal]

    def score(evaluation: DealEvaluation) -> tuple[float, int]:
        discount = evaluation.discount_pct or 0.0
        overshoot = 0
        if evaluation.matched_rule_price and evaluation.price:
            overshoot = evaluation.matched_rule_price - evaluation.price
        elif evaluation.market_median and evaluation.price:
            overshoot = evaluation.market_median - evaluation.price
        return (discount, overshoot)

    return sorted(deals, key=score, reverse=True)


def detect_accessory(item: AvitoItem) -> str | None:
    """Быстрая проверка «это аксессуар, а не телефон» по заголовку."""

    title = normalize_text(item.title)
    if not title:
        return None
    for word in ACCESSORY_STOP_WORDS:
        needle = normalize_text(word)
        if f" {needle} " in f" {title} ":
            return word
    if (
        "iphone" not in title
        and "айфон" not in normalize_text(item.description)[:200]
        and re.search(r"\b(?:для|под)\s+iphone\b", title)
    ):
        return "для iphone"
    return None
