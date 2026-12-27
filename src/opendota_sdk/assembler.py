"""Model assembler that builds domain models from raw constants payloads."""

import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from enum import Enum
from typing import Any, TypeVar

from opendota_sdk._errors import OpenDotaError
from opendota_sdk._records import ItemRecord
from opendota_sdk.enums import (
    BenchmarkMetric,
    HeroAttackType,
    HeroPrimaryAttribute,
    HeroRole,
    HeroSkillBracket,
    PlayerMedal,
)
from opendota_sdk.models import (
    AbilityBehavior,
    Attribute,
    BenchmarkPoint,
    DamageType,
    Dispellable,
    Hero,
    HeroAbility,
    HeroBenchmark,
    HeroBenchmarks,
    HeroBracketStats,
    HeroItemPopularity,
    HeroMatchup,
    HeroMatchups,
    HeroStats,
    HeroTalent,
    Item,
    ItemAbility,
    ItemAbilityType,
    ItemQuality,
    ItemTargetTeam,
    ItemTargetType,
    Player,
    PlayerAlias,
    PlayerHero,
    PlayerHeroes,
    PlayerRank,
    PlayerWinLoss,
    PopularItem,
)

E = TypeVar("E", bound=Enum)
N = TypeVar("N", int, float)

logger = logging.getLogger(__name__)

# `/heroes/{id}/itemPopularity` keys, in game order, mapped to `HeroItemPopularity` fields.
_ITEM_POPULARITY_PHASES = (
    ("start_game_items", "start_game"),
    ("early_game_items", "early_game"),
    ("mid_game_items", "mid_game"),
    ("late_game_items", "late_game"),
)


class Assembler:
    """Generic assembler with reusable normalization helpers."""

    def normalize_item(self, raw: dict[str, Any] | ItemRecord) -> Item:
        """Build an Item model from raw item payload or an ItemRecord."""
        if isinstance(raw, ItemRecord):
            record = raw
        else:
            record = ItemRecord.from_raw(raw)

        descriptive_name = self._normalize_str(record.dname) or ""
        name = self._normalize_str(record.name) or descriptive_name or ""
        if not descriptive_name:
            # dotaconstants omits dname for some items; humanize the slug instead of exposing it raw.
            name = self._humanize_slug(name)

        return Item(
            id=self._require_int(record.id),
            name=name,
            image=self._normalize_str(record.img) or "",
            cost=self._require_int(record.cost),
            created=self._require_bool(record.created),
            mana_cost=self._require_bool_or_int(record.mc),
            health_cost=self._require_bool_or_int(record.hc),
            cooldown=self._require_bool_or_int(record.cd),
            descriptive_name=descriptive_name,
            lore=self._normalize_str(record.lore) or "",
            hints=self._normalize_str_list(record.hint),
            notes=self._normalize_str(record.notes) or "",
            description=self._normalize_str(record.desc) or "",
            quality=self._normalize_enum(record.qual, ItemQuality),
            damage_type=self._normalize_enum(record.dmg_type, DamageType),
            dispellable=self._normalize_enum(record.dispellable, Dispellable),
            target_team=self._normalize_target_team(record.target_team),
            behaviors=self._normalize_behaviors(record.behavior),
            charges=self._require_bool_or_int(record.charges),
            black_king_bar_pierce=self._normalize_bool(record.bkbpierce),
            tier=self._normalize_int(record.tier),
            attributes=self._normalize_attributes(record.attrib),
            abilities=self._normalize_abilities(record.abilities),
            target_types=self._normalize_target_types(record.target_type),
            components=self._normalize_components(record.components),
            raw=record.raw,
        )

    def normalize_record(self, raw: dict[str, Any]) -> ItemRecord:
        """Build an ItemRecord from raw payload."""
        return ItemRecord.from_raw(raw)

    def list_items(
        self, raw_items: Sequence[dict[str, Any] | ItemRecord]
    ) -> list[Item]:
        """Build Item models from raw payloads."""
        return [self.normalize_item(raw) for raw in raw_items]

    def get_item(self, raw_item: dict[str, Any] | ItemRecord) -> Item:
        """Build a single Item model from a raw payload."""
        return self.normalize_item(raw_item)

    def normalize_hero_ability(
        self, name: str, raw: dict[str, Any] | None
    ) -> HeroAbility:
        """Build a HeroAbility from a /constants/abilities entry (or a name-only stub if not found)."""
        if raw is None:
            return HeroAbility(name=name, title=self._humanize_slug(name))

        title = self._normalize_str(raw.get("dname")) or self._humanize_slug(name)
        return HeroAbility(
            name=name,
            title=title,
            description=self._normalize_str(raw.get("desc")) or "",
            behaviors=self._normalize_behaviors(raw.get("behavior")),
            damage_type=self._normalize_enum(raw.get("dmg_type"), DamageType),
            attributes=self._normalize_attributes(raw.get("attrib")),
            is_innate=raw.get("is_innate") is True,
            mana_cost=self._normalize_float_list(raw.get("mc")),
            cooldown=self._normalize_float_list(raw.get("cd")),
        )

    def normalize_hero_talent(
        self,
        raw: dict[str, Any],
        *,
        abilities_by_name: dict[str, dict[str, Any]] | None = None,
    ) -> HeroTalent:
        """Build a HeroTalent from a hero_abilities.json talent entry."""
        name = self._normalize_str(raw.get("name")) or ""
        talent_data = (abilities_by_name or {}).get(name)
        title = self._humanize_slug(name)
        if talent_data is not None:
            title = self._normalize_str(talent_data.get("dname")) or title
        return HeroTalent(
            name=name,
            level=self._require_int(raw.get("level")),
            title=title,
        )

    def _flatten_ability_names(self, value: Any) -> list[str]:
        """Flatten one level of nesting (e.g. Monkey King's transform-state pair)."""
        if not isinstance(value, list):
            return []
        names: list[str] = []
        for entry in value:
            if isinstance(entry, list):
                names.extend(str(item) for item in entry)
            else:
                names.append(str(entry))
        return names

    def normalize_hero(
        self,
        merged: dict[str, Any],
        *,
        abilities_by_name: dict[str, dict[str, Any]] | None = None,
    ) -> Hero:
        """Build a Hero model from a merged /heroes + /constants/heroes payload."""
        hero_id = self._normalize_int(merged.get("id"))
        name = self._normalize_str(merged.get("name"))
        localized_name = self._normalize_str(merged.get("localized_name"))
        primary_attribute = self._normalize_enum(
            merged.get("primary_attr"), HeroPrimaryAttribute
        )
        attack_type = self._normalize_enum(merged.get("attack_type"), HeroAttackType)
        if (
            hero_id is None
            or not name
            or not localized_name
            or primary_attribute is None
            or attack_type is None
        ):
            raise OpenDotaError(
                "Cannot build Hero: missing or malformed id/name/localized_name/"
                f"primary_attr/attack_type in payload {merged!r}"
            )

        abilities_by_name = abilities_by_name or {}
        abilities = [
            self.normalize_hero_ability(
                ability_name, abilities_by_name.get(ability_name)
            )
            for ability_name in self._flatten_ability_names(merged.get("abilities"))
        ]
        talents = [
            self.normalize_hero_talent(entry, abilities_by_name=abilities_by_name)
            for entry in self._normalize_dict_list(merged.get("talents"))
        ]

        return Hero(
            id=hero_id,
            name=name,
            localized_name=localized_name,
            primary_attribute=primary_attribute,
            attack_type=attack_type,
            roles=self._normalize_enum_list(merged.get("roles"), HeroRole),
            legs=self._require_int(merged.get("legs")),
            image=self._normalize_str(merged.get("img")) or "",
            icon=self._normalize_str(merged.get("icon")) or "",
            base_health=self._require_int(merged.get("base_health")),
            base_health_regen=self._require_float(merged.get("base_health_regen")),
            base_mana=self._require_int(merged.get("base_mana")),
            base_mana_regen=self._require_float(merged.get("base_mana_regen")),
            base_armor=self._require_float(merged.get("base_armor")),
            base_magic_resistance=self._require_int(merged.get("base_mr")),
            base_attack_min=self._require_int(merged.get("base_attack_min")),
            base_attack_max=self._require_int(merged.get("base_attack_max")),
            base_attack_time=self._require_int(merged.get("base_attack_time")),
            base_strength=self._require_int(merged.get("base_str")),
            base_agility=self._require_int(merged.get("base_agi")),
            base_intelligence=self._require_int(merged.get("base_int")),
            strength_gain=self._require_float(merged.get("str_gain")),
            agility_gain=self._require_float(merged.get("agi_gain")),
            intelligence_gain=self._require_float(merged.get("int_gain")),
            attack_point=self._require_float(merged.get("attack_point")),
            attack_range=self._require_int(merged.get("attack_range")),
            projectile_speed=self._require_int(merged.get("projectile_speed")),
            attack_rate=self._require_float(merged.get("attack_rate")),
            move_speed=self._require_int(merged.get("move_speed")),
            turn_rate=self._normalize_float(merged.get("turn_rate")),
            captains_mode_enabled=self._require_bool(merged.get("cm_enabled")),
            day_vision=self._require_int(merged.get("day_vision")),
            night_vision=self._require_int(merged.get("night_vision")),
            abilities=abilities,
            talents=talents,
            lore=self._normalize_str(merged.get("lore")) or "",
            raw=dict(merged),
        )

    def _hero_stats_identity(self, raw: dict[str, Any]) -> tuple[int, str]:
        """Read and validate the id and internal name of a /heroStats entry."""
        hero_id = self._normalize_int(raw.get("id"))
        hero_name = self._normalize_str(raw.get("name"))
        if hero_id is None or not hero_name:
            raise OpenDotaError(
                f"Cannot build HeroStats: missing or malformed id/name in payload {raw!r}"
            )
        return hero_id, hero_name

    def normalize_hero_stats(self, raw: dict[str, Any], *, hero: Hero) -> HeroStats:
        """Build a HeroStats model from a /heroStats entry.

        Args:
            raw: One entry of the `/heroStats` payload.
            hero: The hero the entry belongs to, already resolved by the caller.

        Returns:
            The assembled statistics.

        Raises:
            OpenDotaError: If the entry has no usable `id` or `name`.
        """
        hero_id, hero_name = self._hero_stats_identity(raw)

        return HeroStats(
            hero_id=hero_id,
            hero_name=hero_name,
            hero=hero,
            brackets=self._normalize_brackets(raw),
            pub_picks=self._require_int(raw.get("pub_pick")),
            pub_wins=self._require_int(raw.get("pub_win")),
            turbo_picks=self._require_int(raw.get("turbo_picks")),
            turbo_wins=self._require_int(raw.get("turbo_wins")),
            pro_picks=self._require_int(raw.get("pro_pick")),
            pro_wins=self._require_int(raw.get("pro_win")),
            pro_bans=self._require_int(raw.get("pro_ban")),
            pub_picks_trend=self._normalize_int_list(raw.get("pub_pick_trend")),
            pub_wins_trend=self._normalize_int_list(raw.get("pub_win_trend")),
            turbo_picks_trend=self._normalize_int_list(raw.get("turbo_picks_trend")),
            turbo_wins_trend=self._normalize_int_list(raw.get("turbo_wins_trend")),
            raw=dict(raw),
        )

    def list_hero_stats(
        self,
        raw_stats: Sequence[dict[str, Any]],
        *,
        heroes_by_id: Mapping[int, Hero],
    ) -> list[HeroStats]:
        """Build HeroStats models from a /heroStats payload, attaching each `Hero`.

        Entries whose hero id has no match in `heroes_by_id` -- possible if OpenDota's
        data runs ahead of the hero constants mid-patch -- are left out of the result
        and reported in one warning per payload.

        Args:
            raw_stats: The `/heroStats` payload.
            heroes_by_id: Every known hero, keyed by numeric id.

        Returns:
            The assembled statistics, in payload order.

        Raises:
            OpenDotaError: If an entry has no usable `id` or `name`.
        """
        stats: list[HeroStats] = []
        unresolved: list[int] = []
        for raw in raw_stats:
            hero_id, _ = self._hero_stats_identity(raw)
            hero = heroes_by_id.get(hero_id)
            if hero is None:
                unresolved.append(hero_id)
                continue
            stats.append(self.normalize_hero_stats(raw, hero=hero))

        if unresolved:
            logger.warning(
                "Hero statistics reference %d hero id(s) missing from the hero "
                "constants (%s); leaving them out",
                len(unresolved),
                ", ".join(str(i) for i in sorted(set(unresolved))),
            )
        return stats

    def normalize_hero_item_popularity(
        self,
        raw: Any,
        *,
        hero_id: int,
        items_by_id: Mapping[int, Item],
    ) -> HeroItemPopularity:
        """Build a HeroItemPopularity model, resolving each item id to its `Item`.

        Each phase arrives as `{item_id: purchases}` and is turned into `PopularItem`
        entries sorted most-purchased first (ties broken by item name, so the order is
        stable). A phase missing from the payload is treated as empty. Item ids with no
        match in `items_by_id` -- possible if OpenDota's data runs ahead of the item
        constants mid-patch -- are left out of the lists, kept on `raw`, and reported in
        one warning per payload.

        Args:
            raw: The `/heroes/{hero_id}/itemPopularity` payload.
            hero_id: The hero the payload was fetched for; the payload does not repeat it.
            items_by_id: Every known item, keyed by numeric id.

        Returns:
            The assembled item popularity.

        Raises:
            OpenDotaError: If the payload, or one of its phases, is not a JSON object.
        """
        if not isinstance(raw, dict):
            raise OpenDotaError(
                f"Cannot build HeroItemPopularity for hero {hero_id}: expected an "
                f"object, got {type(raw).__name__}"
            )

        phases: dict[str, list[PopularItem]] = {}
        unresolved: set[str] = set()
        for payload_key, field_name in _ITEM_POPULARITY_PHASES:
            counts = raw.get(payload_key) or {}
            if not isinstance(counts, dict):
                raise OpenDotaError(
                    f"Cannot build HeroItemPopularity for hero {hero_id}: "
                    f"{payload_key!r} is {type(counts).__name__}, expected an object"
                )
            entries: list[PopularItem] = []
            for raw_item_id, raw_purchases in counts.items():
                item_id = self._normalize_int(raw_item_id)
                item = items_by_id.get(item_id) if item_id is not None else None
                if item is None:
                    unresolved.add(str(raw_item_id))
                    continue
                entries.append(
                    PopularItem(item=item, purchases=self._require_int(raw_purchases))
                )
            entries.sort(key=lambda entry: (-entry.purchases, entry.item.name))
            phases[field_name] = entries

        if unresolved:
            logger.warning(
                "Item popularity for hero %d references %d item id(s) missing from "
                "/constants/items (%s); leaving them out",
                hero_id,
                len(unresolved),
                ", ".join(sorted(unresolved, key=lambda key: (len(key), key))),
            )

        return HeroItemPopularity(hero_id=hero_id, raw=dict(raw), **phases)

    def normalize_hero_matchups(
        self,
        raw: Any,
        *,
        hero_id: int,
        heroes_by_id: Mapping[int, Hero],
    ) -> HeroMatchups:
        """Build a HeroMatchups model, resolving each opposing hero id to its `Hero`.

        Entries are sorted most games first, ties broken by the opposing hero's localized
        name, so the order is stable. Opposing hero ids with no match in `heroes_by_id`
        -- possible if OpenDota's data runs ahead of the hero constants mid-patch -- are
        left out of the list, kept on `raw`, and reported in one warning per payload.

        Args:
            raw: The `/heroes/{hero_id}/matchups` payload.
            hero_id: The hero the payload was fetched for; the payload does not repeat it.
            heroes_by_id: Every known hero, keyed by numeric id.

        Returns:
            The assembled matchups.

        Raises:
            OpenDotaError: If the payload is not a JSON list of objects, or an entry has
                no usable `hero_id`, `games_played`, or `wins`.
        """
        if not isinstance(raw, list):
            raise OpenDotaError(
                f"Cannot build HeroMatchups for hero {hero_id}: expected a list, "
                f"got {type(raw).__name__}"
            )

        matchups: list[HeroMatchup] = []
        unresolved: set[int] = set()
        for entry in raw:
            if not isinstance(entry, dict):
                raise OpenDotaError(
                    f"Cannot build HeroMatchups for hero {hero_id}: entry is "
                    f"{type(entry).__name__}, expected an object"
                )
            counts: dict[str, int] = {}
            for key in ("hero_id", "games_played", "wins"):
                value = self._normalize_int(entry.get(key))
                if value is None:
                    raise OpenDotaError(
                        f"Cannot build HeroMatchups for hero {hero_id}: entry has no "
                        f"usable {key!r}: {entry!r}"
                    )
                counts[key] = value
            opponent = heroes_by_id.get(counts["hero_id"])
            if opponent is None:
                unresolved.add(counts["hero_id"])
                continue
            matchups.append(
                HeroMatchup(
                    hero=opponent,
                    games_played=counts["games_played"],
                    wins=counts["wins"],
                )
            )
        matchups.sort(key=lambda m: (-m.games_played, m.hero.localized_name))

        if unresolved:
            logger.warning(
                "Matchups for hero %d reference %d hero id(s) missing from the hero "
                "constants (%s); leaving them out",
                hero_id,
                len(unresolved),
                ", ".join(str(i) for i in sorted(unresolved)),
            )

        return HeroMatchups(
            hero_id=hero_id, matchups=matchups, raw=[dict(e) for e in raw]
        )

    def normalize_hero_benchmarks(self, raw: Any, *, hero_id: int) -> HeroBenchmarks:
        """Build a HeroBenchmarks model from a `/benchmarks` payload.

        Points are sorted by ascending percentile. A `null` value becomes `None`, never
        zero. Metric keys with no `BenchmarkMetric` member are kept under their plain
        string and reported once at DEBUG, so a new metric is noticed.

        Args:
            raw: The `/benchmarks?hero_id=...` payload.
            hero_id: The hero the payload was fetched for.

        Returns:
            The assembled benchmarks.

        Raises:
            OpenDotaError: If the payload has no `result` object, a metric is not a list,
                or a point has no numeric `percentile` or a non-numeric `value`.
        """
        result = raw.get("result") if isinstance(raw, dict) else None
        if not isinstance(result, dict):
            raise OpenDotaError(
                f"Cannot build HeroBenchmarks for hero {hero_id}: expected an object "
                f"with a 'result' object, got {type(raw).__name__}"
            )

        metrics: dict[BenchmarkMetric | str, HeroBenchmark] = {}
        unknown: list[str] = []
        for key, entries in result.items():
            if not isinstance(entries, list):
                raise OpenDotaError(
                    f"Cannot build HeroBenchmarks for hero {hero_id}: metric {key!r} "
                    f"is {type(entries).__name__}, expected a list"
                )
            points: list[BenchmarkPoint] = []
            for entry in entries:
                if not isinstance(entry, dict):
                    raise OpenDotaError(
                        f"Cannot build HeroBenchmarks for hero {hero_id}: metric "
                        f"{key!r} has an unusable point: {entry!r}"
                    )
                percentile = self._normalize_float(entry.get("percentile"))
                value = self._normalize_float(entry.get("value"))
                if percentile is None or (
                    value is None and entry.get("value") is not None
                ):
                    raise OpenDotaError(
                        f"Cannot build HeroBenchmarks for hero {hero_id}: metric "
                        f"{key!r} has an unusable point: {entry!r}"
                    )
                points.append(BenchmarkPoint(percentile=percentile, value=value))
            points.sort(key=lambda point: point.percentile)
            metric: BenchmarkMetric | str
            try:
                metric = BenchmarkMetric(key)
            except ValueError:
                metric = key
                unknown.append(key)
            metrics[metric] = HeroBenchmark(metric=metric, points=points)

        if unknown:
            logger.debug(
                "Benchmarks for hero %d include %d metric(s) with no BenchmarkMetric "
                "member (%s); keeping them under their plain keys",
                hero_id,
                len(unknown),
                ", ".join(sorted(unknown)),
            )

        return HeroBenchmarks(hero_id=hero_id, metrics=metrics, raw=dict(raw))

    def normalize_player(self, raw: Any, *, account_id: int) -> Player:
        """Build a Player model from a `/players/{account_id}` payload.

        A `null` stays `None`, never zero or an empty string. `rank_tier` is decoded into
        a `PlayerRank`. An unknown account id (a profile with no name and every rank
        field `null`) is a valid payload and yields an empty `Player`.

        Args:
            raw: The `/players/{account_id}` payload.
            account_id: The account id the payload was fetched for.

        Returns:
            The assembled player.

        Raises:
            OpenDotaError: If the payload is not an object with a `profile` object, a
                non-null `rank_tier` does not decode to a known medal, or a non-null
                timestamp or number is unusable.
        """
        profile = raw.get("profile") if isinstance(raw, dict) else None
        if not isinstance(profile, dict):
            raise OpenDotaError(
                f"Cannot build Player {account_id}: expected an object with a "
                f"'profile' object, got {type(raw).__name__}"
            )

        rank = self._normalize_player_rank(raw.get("rank_tier"), account_id)
        leaderboard_rank = self._require_nullable(
            self._normalize_int(raw.get("leaderboard_rank")),
            raw.get("leaderboard_rank"),
            "leaderboard_rank",
            account_id,
        )
        estimated_mmr = self._require_nullable(
            self._normalize_float(raw.get("computed_mmr")),
            raw.get("computed_mmr"),
            "computed_mmr",
            account_id,
        )

        aliases_raw = raw.get("aliases")
        if aliases_raw is None:
            aliases_raw = []
        if not isinstance(aliases_raw, list):
            raise OpenDotaError(
                f"Cannot build Player {account_id}: 'aliases' is "
                f"{type(aliases_raw).__name__}, expected a list"
            )
        aliases: list[PlayerAlias] = []
        for entry in aliases_raw:
            persona_name = entry.get("personaname") if isinstance(entry, dict) else None
            if not isinstance(persona_name, str):
                raise OpenDotaError(
                    f"Cannot build Player {account_id}: unusable alias: {entry!r}"
                )
            aliases.append(
                PlayerAlias(
                    persona_name=persona_name,
                    since=self._normalize_timestamp(
                        entry.get("name_since"), "name_since", account_id
                    ),
                )
            )

        return Player(
            account_id=account_id,
            persona_name=self._normalize_str(profile.get("personaname")),
            name=self._normalize_str(profile.get("name")),
            avatar_url=self._normalize_str(profile.get("avatar")),
            profile_url=self._normalize_str(profile.get("profileurl")),
            steam_id=self._normalize_str(profile.get("steamid")),
            is_plus=bool(self._normalize_bool(profile.get("plus"), False)),
            last_login=self._normalize_timestamp(
                profile.get("last_login"), "last_login", account_id
            ),
            country_code=self._normalize_str(profile.get("loccountrycode")),
            rank=rank,
            leaderboard_rank=leaderboard_rank,
            estimated_mmr=estimated_mmr,
            aliases=aliases,
            raw=dict(raw),
        )

    def normalize_player_heroes(
        self,
        raw: Any,
        *,
        account_id: int,
        heroes_by_id: Mapping[int, Hero],
    ) -> PlayerHeroes:
        """Build a PlayerHeroes model, resolving each hero id to its `Hero`.

        Entries with no games in any role are left out of the list (OpenDota sends one
        per hero) and kept on `raw`. `last_played` becomes a UTC `datetime`, or `None`
        for `0`. Sorted most games first, ties by localized name. Hero ids with games
        but no match in `heroes_by_id` are left out, kept on `raw`, and reported in one
        warning per payload.

        Args:
            raw: The `/players/{account_id}/heroes` payload.
            account_id: The account the payload was fetched for; it is not repeated in it.
            heroes_by_id: Every known hero, keyed by numeric id.

        Returns:
            The assembled record.

        Raises:
            OpenDotaError: If the payload is not a JSON list of objects, or an entry has
                a missing or non-integer field.
        """
        if not isinstance(raw, list):
            raise OpenDotaError(
                f"Cannot build PlayerHeroes for player {account_id}: expected a list, "
                f"got {type(raw).__name__}"
            )

        keys = (
            "hero_id",
            "last_played",
            "games",
            "win",
            "with_games",
            "with_win",
            "against_games",
            "against_win",
        )
        heroes: list[PlayerHero] = []
        unresolved: set[int] = set()
        for entry in raw:
            if not isinstance(entry, dict):
                raise OpenDotaError(
                    f"Cannot build PlayerHeroes for player {account_id}: entry is "
                    f"{type(entry).__name__}, expected an object"
                )
            counts: dict[str, int] = {}
            for key in keys:
                value = self._normalize_int(entry.get(key))
                if value is None:
                    raise OpenDotaError(
                        f"Cannot build PlayerHeroes for player {account_id}: entry has "
                        f"no usable {key!r}: {entry!r}"
                    )
                counts[key] = value
            if not (counts["games"] or counts["with_games"] or counts["against_games"]):
                continue
            hero = heroes_by_id.get(counts["hero_id"])
            if hero is None:
                unresolved.add(counts["hero_id"])
                continue
            last_played = counts["last_played"]
            heroes.append(
                PlayerHero(
                    hero=hero,
                    games=counts["games"],
                    wins=counts["win"],
                    with_games=counts["with_games"],
                    with_wins=counts["with_win"],
                    against_games=counts["against_games"],
                    against_wins=counts["against_win"],
                    last_played=(
                        datetime.fromtimestamp(last_played, UTC)
                        if last_played > 0
                        else None
                    ),
                )
            )
        heroes.sort(key=lambda h: (-h.games, h.hero.localized_name))

        if unresolved:
            logger.warning(
                "Heroes for player %d reference %d hero id(s) missing from the hero "
                "constants (%s); leaving them out",
                account_id,
                len(unresolved),
                ", ".join(str(i) for i in sorted(unresolved)),
            )

        return PlayerHeroes(
            account_id=account_id, heroes=heroes, raw=[dict(e) for e in raw]
        )

    def normalize_player_win_loss(self, raw: Any, *, account_id: int) -> PlayerWinLoss:
        """Build a PlayerWinLoss model from a `/players/{account_id}/wl` payload.

        Args:
            raw: The `/players/{account_id}/wl` payload, `{"win": int, "lose": int}`.
            account_id: The account the payload was fetched for; it is not repeated in it.

        Returns:
            The assembled record. An all-zero payload is valid.

        Raises:
            OpenDotaError: If the payload is not an object, or `win` or `lose` is
                missing, not an integer, or negative.
        """
        if not isinstance(raw, dict):
            raise OpenDotaError(
                f"Cannot build PlayerWinLoss for player {account_id}: expected an "
                f"object, got {type(raw).__name__}"
            )
        counts: dict[str, int] = {}
        for key in ("win", "lose"):
            value = raw.get(key)
            number = None if isinstance(value, bool) else self._normalize_int(value)
            if number is None or number < 0:
                raise OpenDotaError(
                    f"Cannot build PlayerWinLoss for player {account_id}: {key!r} is "
                    f"{value!r}, expected a non-negative integer"
                )
            counts[key] = number
        return PlayerWinLoss(
            account_id=account_id,
            wins=counts["win"],
            losses=counts["lose"],
            raw=dict(raw),
        )

    def _normalize_player_rank(self, value: Any, account_id: int) -> PlayerRank | None:
        """Decode `rank_tier` (tens digit medal, units digit stars); `None` for null."""
        if value is None:
            return None
        tier = self._normalize_int(value)
        medal = self._normalize_enum(tier // 10, PlayerMedal) if tier else None
        if tier is None or medal is None:
            raise OpenDotaError(
                f"Cannot build Player {account_id}: 'rank_tier' {value!r} is not a "
                "known medal"
            )
        return PlayerRank(medal=medal, stars=tier % 10)

    def _normalize_timestamp(
        self, value: Any, key: str, account_id: int
    ) -> datetime | None:
        """Parse an ISO 8601 timestamp; `None` for null, an error for anything else."""
        if value is None:
            return None
        parsed: datetime | None = None
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value)
            except ValueError:
                parsed = None
        if parsed is None:
            raise OpenDotaError(
                f"Cannot build Player {account_id}: {key!r} is not a timestamp: "
                f"{value!r}"
            )
        return parsed

    def _require_nullable(
        self, normalized: N | None, original: Any, key: str, account_id: int
    ) -> N | None:
        """Pass a normalized value through, but reject one that failed to parse."""
        if normalized is None and original is not None:
            raise OpenDotaError(
                f"Cannot build Player {account_id}: {key!r} is not usable: {original!r}"
            )
        return normalized

    def _normalize_brackets(self, raw: dict[str, Any]) -> list[HeroBracketStats]:
        """Fold the flat `{bracket}_pick`/`{bracket}_win` keys into typed entries."""
        brackets: list[HeroBracketStats] = []
        for bracket in HeroSkillBracket:
            picks = self._normalize_int(raw.get(f"{bracket.value}_pick"))
            wins = self._normalize_int(raw.get(f"{bracket.value}_win"))
            if picks is None and wins is None:
                continue
            brackets.append(
                HeroBracketStats(bracket=bracket, picks=picks or 0, wins=wins or 0)
            )
        return brackets

    def _require_bool(self, value: Any) -> bool:
        normalized = self._normalize_bool(value)
        return normalized if normalized is not None else False

    def _require_int(self, value: Any) -> int:
        normalized = self._normalize_int(value)
        return normalized if normalized is not None else 0

    def _require_float(self, value: Any) -> float:
        normalized = self._normalize_float(value)
        return normalized if normalized is not None else 0.0

    def _normalize_float(
        self, value: Any, default: float | None = None
    ) -> float | None:
        if value is None:
            return default
        if isinstance(value, bool):
            return default
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value.strip())
            except ValueError:
                return default
        return default

    def _require_bool_or_int(self, value: Any) -> bool | int:
        normalized = self._normalize_bool_or_int(value)
        return normalized if normalized is not None else False

    def _normalize_bool(self, value: Any, default: bool | None = None) -> bool | None:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lower = value.strip().lower()
            if lower in {"yes", "true", "1"}:
                return True
            if lower in {"no", "false", "0"}:
                return False
        if isinstance(value, (int, float)):
            return bool(value)
        return default

    def _normalize_int(self, value: Any, default: int | None = None) -> int | None:
        if value is None:
            return default
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str):
            try:
                return int(value.strip())
            except ValueError:
                return default
        return default

    def _normalize_bool_or_int(
        self, value: Any, default: bool | int | None = None
    ) -> bool | int | None:
        if isinstance(value, bool):
            return value
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str):
            stripped = value.strip().lower()
            if stripped in {"yes", "true", "1"}:
                return True
            if stripped in {"no", "false", "0"}:
                return False
            try:
                return int(stripped)
            except ValueError:
                return default
        return default

    def _normalize_str(self, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return value
        return str(value)

    def _humanize_slug(self, slug: str) -> str:
        return slug.replace("_", " ").title()

    def _normalize_enum(self, value: Any, enum_type: type[E]) -> E | None:
        if value is None:
            return None
        if isinstance(value, list):
            for item in value:
                try:
                    return enum_type(item)
                except ValueError:
                    continue
            return None
        try:
            return enum_type(value)
        except ValueError:
            return None

    def _normalize_str_list(self, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item) for item in value if item is not None]
        return [str(value)]

    def _normalize_dict_list(self, value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []
        return [entry for entry in value if isinstance(entry, dict)]

    def _normalize_attributes(self, value: Any) -> list[Attribute]:
        attributes: list[Attribute] = []
        for entry in self._normalize_dict_list(value):
            raw_value = entry.get("value", "")
            values = raw_value if isinstance(raw_value, list) else [raw_value]
            attributes.append(
                Attribute(
                    key=str(entry.get("key", "")),
                    value=[str(item) for item in values],
                    display=entry.get("display", entry.get("header")),
                    generated=bool(entry.get("generated", False)),
                )
            )
        return attributes

    def _normalize_abilities(self, value: Any) -> list[ItemAbility]:
        abilities: list[ItemAbility] = []
        for entry in self._normalize_dict_list(value):
            ability_type = self._normalize_enum(entry.get("type"), ItemAbilityType)
            if ability_type is None:
                continue
            abilities.append(
                ItemAbility(
                    type=ability_type,
                    title=str(entry.get("title", "")),
                    description=str(entry.get("description", "")),
                )
            )
        return abilities

    def _normalize_behaviors(self, value: Any) -> bool | list[AbilityBehavior]:
        if isinstance(value, bool):
            return value

        if isinstance(value, str):
            values = [part.strip() for part in value.split(",") if part.strip()]
        else:
            values = self._normalize_str_list(value)

        behaviors: list[AbilityBehavior] = []
        for item in values:
            try:
                behaviors.append(AbilityBehavior(item))
            except ValueError:
                continue

        return behaviors if behaviors else False

    def _normalize_target_team(self, value: Any) -> ItemTargetTeam | None:
        normalized = self._normalize_str_list(value)
        if not normalized:
            return None
        return self._normalize_enum(normalized[0], ItemTargetTeam)

    def _normalize_target_types(self, value: Any) -> list[ItemTargetType]:
        return self._normalize_enum_list(value, ItemTargetType)

    def _normalize_enum_list(self, value: Any, enum_type: type[E]) -> list[E]:
        return [
            enum_value
            for entry in self._normalize_str_list(value)
            if (enum_value := self._normalize_enum(entry, enum_type)) is not None
        ]

    def _normalize_int_list(self, value: Any) -> list[int]:
        """Normalize a scalar or list of integers, skipping unparseable entries."""
        entries = value if isinstance(value, list) else [value]
        return [
            normalized
            for entry in entries
            if (normalized := self._normalize_int(entry)) is not None
        ]

    def _normalize_float_list(self, value: Any) -> list[float]:
        """Normalize a scalar or list of numeric strings, skipping unparseable entries."""
        entries = value if isinstance(value, list) else [value]
        return [
            normalized
            for entry in entries
            if (normalized := self._normalize_float(entry)) is not None
        ]

    def _normalize_components(self, value: Any) -> list[str]:
        """Normalize component names, dropping `None` and blank entries.

        OpenDota stores a literal `""` in six items' component lists; it names no item.
        """
        return [name for name in self._normalize_str_list(value) if name.strip()]
