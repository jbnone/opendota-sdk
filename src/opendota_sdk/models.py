"""Typed domain models for items, heroes, hero statistics, hero data, and players.

Every model here is a frozen dataclass assembled by the SDK from one or more OpenDota
payloads. Callers receive these instead of raw dictionaries; the original payload is
retained on `raw` for the top-level models (`Item`, `Hero`, `HeroStats`,
`HeroItemPopularity`).
"""

import math
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from opendota_sdk._context import active_client
from opendota_sdk.enums import (
    BenchmarkMetric,
    HeroAttackType,
    HeroName,
    HeroPrimaryAttribute,
    HeroRole,
    HeroSkillBracket,
    PlayerMedal,
)


class ItemQuality(str, Enum):
    """Item quality/rarity classification."""

    ARTIFACT = "artifact"
    COMMON = "common"
    COMPONENT = "component"
    CONSUMABLE = "consumable"
    CONSUMABLE_LANING = "consumable;laning"
    EPIC = "epic"
    RARE = "rare"
    SECRET_SHOP = "secret_shop"


class DamageType(str, Enum):
    """Damage type dealt by an item or ability effect."""

    MAGICAL = "Magical"
    PHYSICAL = "Physical"


class Dispellable(str, Enum):
    """Whether an item effect can be dispelled."""

    YES = "Yes"
    NO = "No"
    STRONG_DISPELS_ONLY = "Strong Dispels Only"


class ItemAbilityType(str, Enum):
    """Classification of item abilities."""

    ACTIVE = "active"
    PASSIVE = "passive"
    USE = "use"
    UPGRADE = "upgrade"
    TOGGLE = "toggle"


class ItemTargetTeam(str, Enum):
    """Which team an item's effect can target."""

    FRIENDLY = "Friendly"
    ENEMY = "Enemy"
    BOTH = "Both"


class ItemTargetType(str, Enum):
    """Which kind of unit an item's effect can target."""

    HERO = "Hero"
    BASIC = "Basic"
    TREE = "Tree"
    BUILDING = "Building"


@dataclass(frozen=True)
class ItemAbility:
    """An effect an item itself grants.

    Attributes:
        type: How the effect is triggered (active, passive, toggle, ...).
        title: Display name of the effect.
        description: Tooltip text describing the effect.
    """

    type: ItemAbilityType
    title: str
    description: str


@dataclass(frozen=True)
class Attribute:
    """A labeled key/value tooltip stat, shared by item and ability data.

    Attributes:
        key: Internal stat key (e.g. `"bonus_damage"`).
        value: Per-level values as strings. A single-element list means the stat is
            flat (no level scaling).
        display: Tooltip template for the stat, if the constants provide one.
        generated: Whether the tooltip entry was auto-generated rather than authored.
    """

    key: str
    value: list[str]
    display: str | None = field(default=None)
    generated: bool = False


class AbilityBehavior(str, Enum):
    """How an ability casts, shared by item-granted and hero-innate abilities."""

    AREA_OF_EFFECT = "AOE"
    CHANNELED = "Channeled"
    HIDDEN = "Hidden"
    INSTANT_CAST = "Instant Cast"
    NO_TARGET = "No Target"
    PASSIVE = "Passive"
    POINT_TARGET = "Point Target"
    UNIT_TARGET = "Unit Target"


@dataclass(frozen=True)
class Item:
    """A Dota 2 item enriched with constants data.

    Built from `/constants/items`. Numeric fields that OpenDota reports as `false`
    when absent (`mana_cost`, `health_cost`, `cooldown`, `charges`) keep that
    `bool | int` shape: `False` means the item has no such cost.

    Attributes:
        id: Numeric item id.
        name: Internal item name (e.g. `"blink"`).
        image: Path to the item image, relative to the OpenDota CDN root.
        cost: Gold cost.
        created: Whether the item is a recipe-built item rather than a base purchase.
        mana_cost: Mana cost to use, or `False` if the item has none.
        health_cost: Health cost to use, or `False` if the item has none.
        cooldown: Cooldown in seconds, or `False` if the item has none.
        descriptive_name: Human-readable display name (e.g. `"Blink Dagger"`).
        lore: Flavor text.
        hints: Short usage hints shown in the shop tooltip.
        notes: Additional tooltip notes.
        description: Tooltip description.
        quality: Rarity classification, if known.
        damage_type: Damage type of the item's effect, if any.
        dispellable: Whether the item's effect can be dispelled, if known.
        target_team: Team the item's effect can target, if it targets anything.
        behaviors: Cast behaviors of the item's effect, or `False` if it has none.
        charges: Number of charges the item starts with, or `False` if not charge-based.
        black_king_bar_pierce: Whether the effect pierces Black King Bar's spell
            immunity; `None` when the constants do not say.
        tier: Neutral item tier (1-5), or `None` for non-neutral items.
        attributes: Tooltip stats granted by the item.
        abilities: Effects the item itself grants.
        target_types: Unit kinds the item's effect can target.
        components: Internal names of the items this one is built from.
        raw: The original merged payload this item was assembled from.
    """

    id: int
    name: str
    image: str
    cost: int
    created: bool
    mana_cost: bool | int
    health_cost: bool | int
    cooldown: bool | int

    descriptive_name: str = ""
    lore: str = ""
    hints: list[str] = field(default_factory=list)
    notes: str = ""
    description: str = ""

    quality: ItemQuality | None = None
    damage_type: DamageType | None = None
    dispellable: Dispellable | None = None
    target_team: ItemTargetTeam | None = None
    behaviors: bool | list[AbilityBehavior] = False

    charges: bool | int = False
    black_king_bar_pierce: bool | None = None
    tier: int | None = None

    attributes: list[Attribute] = field(default_factory=list)
    abilities: list[ItemAbility] = field(default_factory=list)
    target_types: list[ItemTargetType] = field(default_factory=list)
    components: list[str] = field(default_factory=list)

    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def as_dict(self) -> dict[str, Any]:
        """Return a copy of the raw payload this item was assembled from.

        Returns:
            A shallow copy of `raw`, safe to mutate.
        """
        return dict(self.raw)

    async def get_components(self) -> list["Item"]:
        """Resolve the items this one is built from to `Item` objects, via the active client.

        Uses the client bound to the current context and its cached item constants, so
        it never makes a request of its own once `get_items()` has run. Empty names in
        `components` are skipped. A name missing from the constants is left out and
        reported in one WARNING; it stays visible in `components`.

        Returns:
            The component items in `components` order, or `[]` if the item has none.

        Raises:
            OpenDotaError: If no client is active, i.e. this is called outside
                `async with OpenDotaAsyncClient()` and without `client.activate()`.
        """
        return await active_client()._get_item_components(item=self)


@dataclass(frozen=True)
class HeroTalent:
    """A hero talent-tree entry (level 10/15/20/25 choice).

    Attributes:
        name: Internal talent name (e.g. `"special_bonus_unique_antimage"`).
        level: Hero level at which the talent becomes available.
        title: Display text of the talent, resolved from `/constants/abilities`.
    """

    name: str
    level: int
    title: str = ""


@dataclass(frozen=True)
class HeroAbility:
    """A hero ability, resolved from `/constants/abilities` by name.

    Attributes:
        name: Internal ability name (e.g. `"antimage_blink"`).
        title: Display name.
        description: Tooltip description.
        behaviors: Cast behaviors, or `False` if the constants list none.
        damage_type: Damage type dealt, if any.
        attributes: Tooltip stats for the ability.
        is_innate: Whether the ability is innate (granted at level 1 without a skill point).
        mana_cost: Per-level mana cost. Empty means none; one value means flat (no level
            scaling); multiple values are ordered by ability level.
        cooldown: Per-level cooldown in seconds, with the same shape as `mana_cost`.
    """

    name: str
    title: str = ""
    description: str = ""
    behaviors: bool | list[AbilityBehavior] = False
    damage_type: DamageType | None = None
    attributes: list[Attribute] = field(default_factory=list)
    is_innate: bool = False
    mana_cost: list[float] = field(default_factory=list)
    cooldown: list[float] = field(default_factory=list)


@dataclass(frozen=True)
class HeroBracketStats:
    """Pick/win counts for one hero in one skill bracket.

    Attributes:
        bracket: The rank bracket these counts belong to.
        picks: Number of matches the hero was picked in.
        wins: Number of those matches the hero won.
    """

    bracket: HeroSkillBracket
    picks: int
    wins: int

    @property
    def win_rate(self) -> float | None:
        """Wins as a fraction of picks.

        Returns:
            A value in `[0.0, 1.0]`, or `None` when the bracket has no picks (as is
            always the case for `HeroSkillBracket.IMMORTAL`, which OpenDota withholds).
        """
        return self.wins / self.picks if self.picks else None


@dataclass(frozen=True)
class PopularItem:
    """One item and how often a hero bought it in a given phase of the game.

    Attributes:
        item: The item, resolved from its id against the item constants.
        purchases: How many times it was bought in that phase across the sampled matches.
            Counts purchases, not matches: an item bought twice in one match counts twice,
            so this can exceed the number of matches sampled.
    """

    item: Item
    purchases: int


@dataclass(frozen=True)
class HeroItemPopularity:
    """What a hero buys, split by phase of the game, from `/heroes/{hero_id}/itemPopularity`.

    OpenDota samples the hero's 100 most recently parsed matches and counts every purchase
    by game time, keeping only items above a cost floor for each phase -- so starting items
    are cheap ones bought before the horn, and late-game items are the big purchases:

    | Phase | Game time | Item cost |
    |---|---|---|
    | `start_game` | at or before 0:00 | 600 gold or less |
    | `early_game` | 0:00 to 10:00 | at least 500 |
    | `mid_game` | 10:00 to 25:00 | at least 1,000 |
    | `late_game` | 25:00 onwards | at least 2,000 |

    Each phase is sorted most-purchased first. OpenDota describes this data as coming from
    professional games; its query in fact samples any parsed match.

    Attributes:
        hero_id: Numeric hero id, matching `Hero.id`.
        start_game: Items bought before the game clock starts.
        early_game: Items bought in the first ten minutes.
        mid_game: Items bought between ten and twenty-five minutes.
        late_game: Items bought from twenty-five minutes on.
        raw: The original payload, keyed by item id. Ids with no matching item are kept
            here even though they are left out of the phase lists.
    """

    hero_id: int
    start_game: list[PopularItem] = field(default_factory=list)
    early_game: list[PopularItem] = field(default_factory=list)
    mid_game: list[PopularItem] = field(default_factory=list)
    late_game: list[PopularItem] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_empty(self) -> bool:
        """Whether OpenDota returned no purchases at all.

        OpenDota answers an unknown hero id the same way as a hero with no parsed matches:
        four empty phases and HTTP 200. This is the way to tell that nothing came back.

        Returns:
            `True` when every phase is empty.
        """
        return not (
            self.start_game or self.early_game or self.mid_game or self.late_game
        )


@dataclass(frozen=True)
class HeroMatchup:
    """One hero's record against a single opposing hero.

    Attributes:
        hero: The opposing hero.
        games_played: Matches in which the two heroes were on opposite teams.
        wins: How many of those matches the queried hero's team won.
    """

    hero: "Hero"
    games_played: int
    wins: int

    @property
    def win_rate(self) -> float | None:
        """The queried hero's wins as a fraction of games played against `hero`.

        Returns:
            A value between 0 and 1, or `None` when `games_played` is zero.
        """
        if self.games_played == 0:
            return None
        return self.wins / self.games_played


@dataclass(frozen=True)
class HeroMatchups:
    """A hero's results against every opposing hero, from `/heroes/{hero_id}/matchups`.

    The query reads OpenDota's Postgres `matches` table, which only receives matches from
    premium and professional-tier leagues, and counts those that started within the last
    year. Public matches are not in it, so these are pro-league results, not ladder
    results. Each match is paired with each of the five heroes on the other team, so one
    match adds one game to each of five matchups. `wins` counts the matches the queried
    hero's team won. OpenDota's docs do not say which matches are sampled; this is what
    its source does.

    Sorted most games first, ties by the opposing hero's localized name.

    Attributes:
        hero_id: Numeric hero id the matchups are for, matching `Hero.id`.
        matchups: One entry per opposing hero that could be resolved to a `Hero`.
        raw: The original payload. Opposing hero ids with no matching `Hero` are kept
            here even though they are left out of `matchups`.
    """

    hero_id: int
    matchups: list[HeroMatchup] = field(default_factory=list)
    raw: list[dict[str, Any]] = field(default_factory=list, repr=False, compare=False)

    def get(self, hero: "Hero | HeroName | str | int") -> HeroMatchup | None:
        """Look up the record against one opposing hero.

        Args:
            hero: The opponent, as a `Hero` or an `int` (both matched by `Hero.id`), or
                as a `HeroName` member or internal-name string such as
                `"npc_dota_hero_antimage"` (matched by `Hero.name`).

        Returns:
            The matchup, or `None` when the pair has no recorded games. The data is
            pro-league only, so `None` means no pro games, not that nothing is known.
        """
        if isinstance(hero, Hero):
            hero = hero.id
        for matchup in self.matchups:
            if isinstance(hero, int):
                if matchup.hero.id == hero:
                    return matchup
            elif matchup.hero.name == hero:
                return matchup
        return None

    @property
    def is_empty(self) -> bool:
        """Whether OpenDota returned no matchups at all.

        OpenDota answers an unknown hero id the same way as a hero with no recent
        matches: an empty list and HTTP 200. This is the way to tell that nothing came
        back.

        Returns:
            `True` when `matchups` is empty.
        """
        return not self.matchups


@dataclass(frozen=True)
class BenchmarkPoint:
    """One point on a benchmark curve.

    Attributes:
        percentile: The fraction of sampled players at or below `value`, between 0 and 1.
        value: The statistic at that percentile, or `None` when OpenDota has no samples.
    """

    percentile: float
    value: float | None


@dataclass(frozen=True)
class HeroBenchmark:
    """The percentile curve of one statistic for one hero.

    Attributes:
        metric: Which statistic this is. A key OpenDota reports that `BenchmarkMetric`
            has no member for is kept as its plain `str`.
        points: The curve, sorted by ascending percentile.
    """

    metric: BenchmarkMetric | str
    points: list[BenchmarkPoint] = field(default_factory=list)

    def value_at(self, percentile: float) -> float | None:
        """Look up the statistic at one of the reported percentiles.

        OpenDota reports 0.1 through 0.9 in steps of 0.1, plus 0.95 and 0.99.

        Args:
            percentile: A fraction between 0 and 1, such as `0.5` for the median.

        Returns:
            The value, or `None` when that percentile is not reported or has no samples.
        """
        for point in self.points:
            if math.isclose(point.percentile, percentile):
                return point.value
        return None


@dataclass(frozen=True)
class HeroBenchmarks:
    """A hero's percentile curves, from `/benchmarks?hero_id={hero_id}`.

    Each value is a sample quantile of recently parsed players on this hero, not an
    all-time average as OpenDota's docs suggest. OpenDota's source samples only a
    fraction of matches (by `match_id`) and reads a rolling window: the previous
    retention epoch, falling back to the current one when that is empty. Turbo matches
    are sampled too, but into separate sets that this endpoint never reads, so the
    curve covers significant non-turbo matches only. This is the unfiltered curve; the
    endpoint's `bracket` and `role` filters are not exposed.

    Attributes:
        hero_id: Numeric hero id, matching `Hero.id`.
        metrics: One curve per statistic, keyed by `BenchmarkMetric` (or the plain key
            for a metric the enum does not know). Use `get()` to look one up.
        raw: The original payload, as returned by the endpoint.
    """

    hero_id: int
    metrics: dict[BenchmarkMetric | str, HeroBenchmark] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def get(self, metric: BenchmarkMetric | str) -> HeroBenchmark | None:
        """Look up one statistic's curve.

        Args:
            metric: A `BenchmarkMetric` member, or the plain key OpenDota uses.

        Returns:
            The curve, or `None` when OpenDota did not report that metric.
        """
        return self.metrics.get(metric)

    @property
    def is_empty(self) -> bool:
        """Whether OpenDota had no samples for this hero.

        OpenDota answers an unknown hero id with HTTP 200, every metric present, and every
        value `null`. This is the way to tell that nothing came back.

        Returns:
            `True` when no metric has a single non-`None` value.
        """
        return all(
            point.value is None
            for benchmark in self.metrics.values()
            for point in benchmark.points
        )


@dataclass(frozen=True)
class HeroStats:
    """Live aggregate pick/win statistics for a hero, from `/heroStats`.

    Attributes:
        hero_id: Numeric hero id, matching `Hero.id`.
        hero_name: Internal hero name, matching `Hero.name`.
        hero: The full `Hero` these statistics belong to, so callers can print display
            names, roles, and attributes without building an id index.
        brackets: Per-bracket pick/win counts, one entry per `HeroSkillBracket`.
        pub_picks: Total public-match picks across all brackets.
        pub_wins: Total public-match wins across all brackets.
        turbo_picks: Total Turbo-mode picks.
        turbo_wins: Total Turbo-mode wins.
        pro_picks: Total professional-match picks.
        pro_wins: Total professional-match wins.
        pro_bans: Total professional-match bans.
        pub_picks_trend: Public picks per day, most recent last.
        pub_wins_trend: Public wins per day, most recent last.
        turbo_picks_trend: Turbo picks per day, most recent last.
        turbo_wins_trend: Turbo wins per day, most recent last.
        raw: The original `/heroStats` entry this was assembled from.
    """

    hero_id: int
    hero_name: str
    hero: "Hero"

    brackets: list[HeroBracketStats] = field(default_factory=list)
    pub_picks: int = 0
    pub_wins: int = 0
    turbo_picks: int = 0
    turbo_wins: int = 0
    pro_picks: int = 0
    pro_wins: int = 0
    pro_bans: int = 0

    pub_picks_trend: list[int] = field(default_factory=list)
    pub_wins_trend: list[int] = field(default_factory=list)
    turbo_picks_trend: list[int] = field(default_factory=list)
    turbo_wins_trend: list[int] = field(default_factory=list)

    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def pub_win_rate(self) -> float | None:
        """Public-match wins as a fraction of picks.

        Returns:
            A value in `[0.0, 1.0]`, or `None` when there are no public picks.
        """
        return self.pub_wins / self.pub_picks if self.pub_picks else None

    @property
    def turbo_win_rate(self) -> float | None:
        """Turbo-mode wins as a fraction of picks.

        Returns:
            A value in `[0.0, 1.0]`, or `None` when there are no Turbo picks.
        """
        return self.turbo_wins / self.turbo_picks if self.turbo_picks else None

    @property
    def pro_win_rate(self) -> float | None:
        """Professional-match wins as a fraction of picks.

        Returns:
            A value in `[0.0, 1.0]`, or `None` when there are no professional picks.
        """
        return self.pro_wins / self.pro_picks if self.pro_picks else None

    def as_dict(self) -> dict[str, Any]:
        """Return a copy of the raw `/heroStats` entry these stats were assembled from.

        Returns:
            A shallow copy of `raw`, safe to mutate.
        """
        return dict(self.raw)


@dataclass(frozen=True)
class Hero:
    """A Dota 2 hero enriched with constants, abilities, talents, and lore.

    Built by merging `/heroes` with `/constants/heroes`, `/constants/hero_abilities`,
    `/constants/abilities`, and `/constants/hero_lore`.

    Attributes:
        id: Numeric hero id.
        name: Internal hero name (e.g. `"npc_dota_hero_antimage"`).
        localized_name: Display name (e.g. `"Anti-Mage"`).
        primary_attribute: The stat that scales the hero's damage.
        attack_type: Whether the hero attacks at melee or ranged distance.
        roles: Suggested in-game roles.
        legs: Number of legs on the hero's model, used by the game engine for animation.
        image: Path to the hero portrait, relative to the OpenDota CDN root.
        icon: Path to the small hero icon, relative to the OpenDota CDN root.
        base_health: Base health before attribute bonuses.
        base_health_regen: Base health regeneration per second.
        base_mana: Base mana before attribute bonuses.
        base_mana_regen: Base mana regeneration per second.
        base_armor: Base armor before agility bonuses.
        base_magic_resistance: Base magic resistance percentage.
        base_attack_min: Minimum base attack damage.
        base_attack_max: Maximum base attack damage.
        base_attack_time: Base attack time (seconds between attacks at 0 attack speed).
        base_strength: Starting strength.
        base_agility: Starting agility.
        base_intelligence: Starting intelligence.
        strength_gain: Strength gained per level.
        agility_gain: Agility gained per level.
        intelligence_gain: Intelligence gained per level.
        attack_point: Delay in seconds between starting an attack and its damage landing.
        attack_range: Attack range in game units.
        projectile_speed: Attack projectile speed; `0` for melee heroes.
        attack_rate: Seconds between attacks at base attack speed.
        move_speed: Base movement speed.
        turn_rate: Degrees per second the hero can rotate, or `None` if not provided.
        captains_mode_enabled: Whether the hero is enabled in Captains Mode drafting.
        day_vision: Vision range during the day.
        night_vision: Vision range at night.
        abilities: The hero's abilities, including innate ones.
        talents: The hero's talent-tree entries.
        lore: Hero backstory.
        raw: The original merged payload this hero was assembled from.
    """

    id: int
    name: str
    localized_name: str
    primary_attribute: HeroPrimaryAttribute
    attack_type: HeroAttackType
    roles: list[HeroRole]
    legs: int
    image: str
    icon: str
    base_health: int
    base_health_regen: float
    base_mana: int
    base_mana_regen: float
    base_armor: float
    base_magic_resistance: int
    base_attack_min: int
    base_attack_max: int
    base_attack_time: int
    base_strength: int
    base_agility: int
    base_intelligence: int
    strength_gain: float
    agility_gain: float
    intelligence_gain: float
    attack_point: float
    attack_range: int
    projectile_speed: int
    attack_rate: float
    move_speed: int
    turn_rate: float | None
    captains_mode_enabled: bool
    day_vision: int
    night_vision: int

    abilities: list[HeroAbility] = field(default_factory=list)
    talents: list[HeroTalent] = field(default_factory=list)
    lore: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def innate_abilities(self) -> list[HeroAbility]:
        """The subset of `abilities` flagged as innate.

        Returns:
            Innate abilities in payload order. Most heroes have one, but the count varies.
        """
        return [ability for ability in self.abilities if ability.is_innate]

    async def get_stats(self) -> HeroStats | None:
        """Fetch this hero's live pick/win statistics via the active client.

        Uses the client bound to the current context and shares its cache: gathering
        `get_stats()` over every hero costs one HTTP request.

        Returns:
            The hero's statistics, or `None` if `/heroStats` has no entry for it.

        Raises:
            OpenDotaError: If no client is active, i.e. this is called outside
                `async with OpenDotaAsyncClient()` and without `client.activate()`.
        """
        return await active_client()._get_hero_stat(hero_id=self.id)

    async def get_item_popularity(self) -> HeroItemPopularity:
        """Fetch what this hero buys in each phase of the game, via the active client.

        Uses the client bound to the current context. Unlike `get_stats()`, this is a
        per-hero endpoint, so gathering it over every hero costs one request per hero,
        not one in total; repeat calls for the same hero are served from that client's
        cache.

        Returns:
            The hero's item popularity, with every item resolved to an `Item`.

        Raises:
            OpenDotaError: If no client is active, i.e. this is called outside
                `async with OpenDotaAsyncClient()` and without `client.activate()`.
        """
        return await active_client()._get_hero_item_popularity(hero_id=self.id)

    async def get_matchups(self) -> HeroMatchups:
        """Fetch this hero's results against every opposing hero, via the active client.

        Uses the client bound to the current context. Like `get_item_popularity()`, this
        is a per-hero endpoint: gathering it over every hero costs one request per hero,
        and repeat calls for the same hero are served from that client's cache.

        Returns:
            The hero's matchups, with every opposing hero resolved to a `Hero`.

        Raises:
            OpenDotaError: If no client is active, i.e. this is called outside
                `async with OpenDotaAsyncClient()` and without `client.activate()`.
        """
        return await active_client()._get_hero_matchups(hero_id=self.id)

    async def get_benchmarks(self) -> HeroBenchmarks:
        """Fetch this hero's percentile curves for GPM, XPM, last hits and more.

        Uses the client bound to the current context. Like `get_matchups()`, this is a
        per-hero endpoint: gathering it over every hero costs one request per hero, and
        repeat calls for the same hero are served from that client's cache.

        Returns:
            The hero's benchmarks, unfiltered by bracket or role.

        Raises:
            OpenDotaError: If no client is active, i.e. this is called outside
                `async with OpenDotaAsyncClient()` and without `client.activate()`.
        """
        return await active_client()._get_hero_benchmarks(hero_id=self.id)

    def as_dict(self) -> dict[str, Any]:
        """Return a copy of the raw merged payload this hero was assembled from.

        Returns:
            A shallow copy of `raw`, safe to mutate.
        """
        return dict(self.raw)


@dataclass(frozen=True)
class PlayerRank:
    """A player's ranked medal, decoded from OpenDota's integer `rank_tier`.

    OpenDota encodes the medal in the tens digit and the stars in the units digit, so
    `rank_tier` 53 is Legend with three stars. Immortal (80) carries no stars; the
    player's place on the leaderboard is `Player.leaderboard_rank`.

    Attributes:
        medal: The medal.
        stars: The star count, the units digit of `rank_tier`.
    """

    medal: PlayerMedal
    stars: int


@dataclass(frozen=True)
class PlayerAlias:
    """A persona name a player has used.

    Attributes:
        persona_name: The Steam persona name.
        since: When OpenDota first recorded the name, or `None` if it gave no time.
    """

    persona_name: str
    since: datetime | None = None


@dataclass(frozen=True)
class Player:
    """A player's profile and rank, from `GET /players/{account_id}`.

    `rank` and `leaderboard_rank` are what OpenDota last stored for the player; `None`
    means OpenDota holds no value, not that the player is unranked. `estimated_mmr` is
    OpenDota's own computed estimate from its `player_computed_mmr` table, not Valve's
    MMR, and this SDK makes no claim about which players have one. The turbo estimate
    (`computed_mmr_turbo`) is available on `raw` only.

    OpenDota answers an unknown account id with HTTP 200 and an empty profile, so
    `get_player()` returns a `Player` for it too; check `is_empty`.

    Attributes:
        account_id: The account id the player was fetched for.
        persona_name: Steam persona name, or `None`.
        name: The name OpenDota lists for notable players, or `None`.
        avatar_url: Steam avatar URL, or `None`.
        profile_url: Steam profile URL, or `None`.
        steam_id: The 64-bit Steam id as a string, or `None`.
        is_plus: Whether the player has Dota Plus.
        last_login: When the player last logged in to OpenDota, or `None`.
        country_code: Two-letter country code, or `None`.
        rank: The ranked medal, or `None` when OpenDota has none.
        leaderboard_rank: Place on the Immortal leaderboard, or `None`.
        estimated_mmr: OpenDota's estimated MMR, or `None`.
        aliases: Persona names the player has used, in the order OpenDota returned them.
        raw: The original payload.
    """

    account_id: int
    persona_name: str | None = None
    name: str | None = None
    avatar_url: str | None = None
    profile_url: str | None = None
    steam_id: str | None = None
    is_plus: bool = False
    last_login: datetime | None = None
    country_code: str | None = None
    rank: PlayerRank | None = None
    leaderboard_rank: int | None = None
    estimated_mmr: float | None = None
    aliases: list[PlayerAlias] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_empty(self) -> bool:
        """Whether OpenDota knows nothing about this account.

        An unknown id comes back as HTTP 200 with no name, avatar, profile URL, rank,
        MMR, or aliases. This is the way to tell that nothing came back.

        Returns:
            `True` when none of those fields hold a value.
        """
        return not (
            self.persona_name
            or self.name
            or self.avatar_url
            or self.profile_url
            or self.rank
            or self.leaderboard_rank is not None
            or self.estimated_mmr is not None
            or self.aliases
        )

    async def get_heroes(self) -> "PlayerHeroes":
        """Fetch the heroes this player has played, via the active client.

        Uses the client bound to the current context. Nothing is cached, like
        `get_player()`: every call is one request, plus the hero constants, which the
        client fetches once.

        Returns:
            The player's hero record, with every hero id resolved to a `Hero`.

        Raises:
            OpenDotaError: If no client is active, i.e. this is called outside
                `async with OpenDotaAsyncClient()` and without `client.activate()`.
        """
        return await active_client()._get_player_heroes(account_id=self.account_id)

    async def get_win_loss(self) -> "PlayerWinLoss":
        """Fetch this player's overall wins and losses, via the active client.

        Uses the client bound to the current context. Nothing is cached, like
        `get_player()`: every call is one request.

        Returns:
            The player's overall record.

        Raises:
            OpenDotaError: If no client is active, i.e. this is called outside
                `async with OpenDotaAsyncClient()` and without `client.activate()`.
        """
        return await active_client()._get_player_win_loss(account_id=self.account_id)


@dataclass(frozen=True)
class PlayerWinLoss:
    """A player's overall wins and losses, from `GET /players/{account_id}/wl`.

    The counts cover every match OpenDota has stored for the player, in any lobby or
    game mode, not only pro-league games. A win is a match where the player's team won.
    OpenDota answers an unknown account, an invalid one, and a player whose match
    history is private with HTTP 200 and zero wins and losses, so a zero record can mean
    either "no games" or "private history"; check `is_empty`. No query filters are used.

    Attributes:
        account_id: The account id the record was fetched for.
        wins: Matches the player's team won.
        losses: Matches the player's team lost (the API calls this key `lose`).
        raw: The original payload.
    """

    account_id: int
    wins: int
    losses: int
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def games(self) -> int:
        """Wins plus losses.

        Returns:
            The number of matches counted.
        """
        return self.wins + self.losses

    @property
    def win_rate(self) -> float | None:
        """Wins as a fraction of all counted matches.

        Returns:
            A value in `[0.0, 1.0]`, or `None` when `games` is zero.
        """
        return self.wins / self.games if self.games else None

    @property
    def is_empty(self) -> bool:
        """Whether OpenDota counted no matches for this account.

        Returns:
            `True` when `games` is zero. That can mean no games or private history.
        """
        return self.games == 0


@dataclass(frozen=True)
class PlayerHero:
    """One hero's record for one player, from `GET /players/{account_id}/heroes`.

    `games` and `wins` count matches where the player played the hero. `with_games`
    counts matches where the hero was on the player's team but played by someone else,
    `against_games` matches where it was on the other team; in `with_wins` and
    `against_wins` a win is a win for the player's team.

    Every count may undercount, `games` and `wins` included, and `last_played` may be
    too early: OpenDota derives them all from per-match hero data that it only stores
    for some of the ways a match reaches it. A match stored without that data adds to
    none of them, so treat `games` as a lower bound, not the player's exact total.

    Attributes:
        hero: The hero.
        games: Matches the player played this hero.
        wins: Of those, matches won.
        with_games: Matches this hero was on the player's team, played by someone else.
        with_wins: Of those, matches the player's team won.
        against_games: Matches this hero was on the other team.
        against_wins: Of those, matches the player's team won.
        last_played: When the player last played the hero, or `None` if never.
    """

    hero: Hero
    games: int
    wins: int
    with_games: int = 0
    with_wins: int = 0
    against_games: int = 0
    against_wins: int = 0
    last_played: datetime | None = None

    @property
    def win_rate(self) -> float | None:
        """Wins as a fraction of the games the player played this hero.

        Returns:
            A value in `[0.0, 1.0]`, or `None` when `games` is zero.
        """
        return self.wins / self.games if self.games else None

    @property
    def with_win_rate(self) -> float | None:
        """The player's team's win rate with this hero on it, played by someone else.

        Returns:
            A value in `[0.0, 1.0]`, or `None` when `with_games` is zero.
        """
        return self.with_wins / self.with_games if self.with_games else None

    @property
    def against_win_rate(self) -> float | None:
        """The player's team's win rate with this hero on the other team.

        Returns:
            A value in `[0.0, 1.0]`, or `None` when `against_games` is zero.
        """
        return self.against_wins / self.against_games if self.against_games else None


@dataclass(frozen=True)
class PlayerHeroes:
    """A player's record on each hero, from `GET /players/{account_id}/heroes`.

    OpenDota answers with one entry per hero in its constants, every count zero for
    heroes never seen, and the same all-zero list for unknown, private, or invalid
    accounts, so an empty result is not an error; check `is_empty`. Heroes with no games
    as the player, as a teammate, or as an opponent are left out of `heroes` and survive
    in `raw`. The counts may undercount (see `PlayerHero`), so a hero missing from
    `heroes` may still have been played.

    Sorted most games first, ties by the hero's localized name.

    Attributes:
        account_id: The account id the record was fetched for.
        heroes: One entry per hero with at least one game in any role.
        raw: The original payload, including every zero-count entry and hero ids that
            could not be resolved to a `Hero`.
    """

    account_id: int
    heroes: list[PlayerHero] = field(default_factory=list)
    raw: list[dict[str, Any]] = field(default_factory=list, repr=False, compare=False)

    def get(self, hero: "Hero | HeroName | str | int") -> PlayerHero | None:
        """Look up the record for one hero.

        Args:
            hero: A `Hero` or an `int` (both matched by `Hero.id`), or a `HeroName`
                member or internal-name string such as `"npc_dota_hero_antimage"`
                (matched by `Hero.name`).

        Returns:
            The entry, or `None` when the player has no games with the hero in any role.
        """
        if isinstance(hero, Hero):
            hero = hero.id
        for entry in self.heroes:
            if isinstance(hero, int):
                if entry.hero.id == hero:
                    return entry
            elif entry.hero.name == hero:
                return entry
        return None

    @property
    def is_empty(self) -> bool:
        """Whether OpenDota holds no games for this account.

        Unknown, private, and never-played accounts all come back as HTTP 200 with every
        count zero. This is the way to tell that nothing came back.

        Returns:
            `True` when `heroes` is empty.
        """
        return not self.heroes
