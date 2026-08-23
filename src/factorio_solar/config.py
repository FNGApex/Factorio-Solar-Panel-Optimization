"""Load, validate and derive the solver configuration.

Design rules:

* Every game constant is data in TOML, never a literal in code.
* Every game constant carries provenance (``verified``/``source``/``quote``).
  An unverified value is refused unless the run opts in, so a number that was
  never confirmed against a source cannot silently reach a solver.
* All derived power arithmetic is exact (``fractions.Fraction``), which lets the
  CP-SAT backend get an exact integer objective for any configuration.

Standard library only, so it can be validated without numpy/scipy installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from math import gcd
from pathlib import Path
import tomllib

SCHEMA_VERSION = 3
_DENOMINATOR_LIMIT = 10**9


class ConfigError(ValueError):
    """Raised for any malformed, missing or unverified configuration value."""


# --------------------------------------------------------------------------
# provenance-carrying scalars
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Value:
    """A game constant plus where it came from."""

    value: float
    verified: bool
    source: str
    quote: str
    path: str

    def require(self, allow_unverified: bool) -> float:
        if not self.verified and not allow_unverified:
            raise ConfigError(
                f"{self.path} = {self.value!r} is not verified.\n"
                f"  Confirm it against a source, set verified = true and fill in\n"
                f"  source/quote in the game-data file, or set\n"
                f"  run.allow_unverified = true to proceed on unverified data."
            )
        return float(self.value)


def _as_value(raw, path: str) -> Value:
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must be a table like {{ value = …, verified = … }}")
    missing = {"value", "verified"} - set(raw)
    if missing:
        raise ConfigError(f"{path} is missing {sorted(missing)}")
    if not isinstance(raw["value"], (int, float)) or isinstance(raw["value"], bool):
        raise ConfigError(f"{path}.value must be a number")
    return Value(
        value=float(raw["value"]),
        verified=bool(raw["verified"]),
        source=str(raw.get("source", "")),
        quote=str(raw.get("quote", "")),
        path=path,
    )


def _exact(x: float) -> Fraction:
    return Fraction(x).limit_denominator(_DENOMINATOR_LIMIT)


# --------------------------------------------------------------------------
# entity geometry
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Distributor:
    """An electric pole or substation at one chosen quality."""

    name: str
    size: int
    wire_offset: float
    supply_area: int
    wire_reach: float
    quality: str

    @property
    def supply_window(self) -> tuple[int, int]:
        """Offsets ``(lo, hi)`` of the supplied square relative to the anchor.

        The supplied square is centred on the entity, so for footprint ``s`` and
        supply side ``A`` it spans ``anchor + (s-A)/2 … anchor + (s+A)/2 - 1``.
        Normal-quality examples: a 2x2 substation with an 18x18 area gives
        ``(-8, 9)``; a 1x1 medium pole with a 7x7 area gives ``(-3, 3)``.
        """
        span = self.supply_area - self.size
        if span % 2:
            raise ConfigError(
                f"{self.name}: supply area {self.supply_area} and footprint "
                f"{self.size} have different parity, so the supplied square "
                f"cannot be centred on the entity."
            )
        lo = (self.size - self.supply_area) // 2
        hi = (self.size + self.supply_area) // 2 - 1
        return lo, hi


@dataclass(frozen=True)
class Building:
    name: str
    size: int


# --------------------------------------------------------------------------
# the whole configuration
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PowerModel:
    """Exact sustained-power arithmetic for the chosen qualities.

        z = min( eta * q_p * P* * N_p ,
                 q_a * C* * (N_a + f * N_r) / (D * c_on) )
    """

    kw_per_panel: Fraction
    kw_per_accumulator: Fraction
    roboport_substitution: Fraction
    accumulator_capacity_kj: Fraction = Fraction(0)
    accumulator_output_flow_kw: Fraction = Fraction(0)
    storage_seconds: Fraction = Fraction(0)

    @property
    def flow_is_binding(self) -> bool:
        """True when discharge rate, not stored energy, limits an accumulator.

        An accumulator can empty itself in ``capacity / output_flow`` seconds.
        If that is longer than the ``c_on * D`` seconds of storage the cycle
        demands, the bank is throughput-limited and the energy-only model
        would overstate its contribution.
        """
        if not self.accumulator_output_flow_kw or not self.storage_seconds:
            return False
        return (self.accumulator_capacity_kj / self.accumulator_output_flow_kw
                > self.storage_seconds)

    @property
    def kw_per_accumulator_effective(self) -> Fraction:
        """Sustained kW an accumulator supports, honouring the flow limit."""
        if self.flow_is_binding:
            return self.accumulator_output_flow_kw
        return self.kw_per_accumulator

    @property
    def accumulator_ratio(self) -> Fraction:
        """Optimal ``N_a / N_p`` — the formula from the video.

        Uses the flow-limited figure, so on a planet with a short night (where
        an accumulator cannot discharge fast enough to use all its stored
        energy) the ratio correctly demands more accumulators.
        """
        return self.kw_per_panel / self.kw_per_accumulator_effective

    @property
    def integer_objective(self) -> tuple[int, int, int]:
        """``(panel_coeff, accumulator_coeff, scale)`` for an exact integer model.

        ``scale * z = min(panel_coeff * N_p, accumulator_coeff * (N_a + f*N_r))``
        with all three values integral, so CP-SAT can optimise ``z`` exactly.
        """
        a, b = self.kw_per_panel, self.kw_per_accumulator_effective
        scale = a.denominator * b.denominator // gcd(a.denominator, b.denominator)
        pa, pb = int(a * scale), int(b * scale)
        common = gcd(gcd(pa, pb), scale)
        return pa // common, pb // common, scale // common

    def power(self, panels: int, accumulators: int, roboports: int = 0) -> Fraction:
        return min(
            self.kw_per_panel * panels,
            self.kw_per_accumulator_effective
            * (accumulators + self.roboport_substitution * roboports),
        )


@dataclass(frozen=True)
class Config:
    name: str
    planet: str
    rows: int
    cols: int
    periodic: bool
    qualities: dict[str, str]
    solar: Building
    accumulator: Building
    roboport: Building
    substation: Distributor
    medium_pole: Distributor
    power: PowerModel
    roboport_positions: tuple[tuple[int, int], ...]
    network: dict
    targets: dict[str, int]
    solver: dict
    constraints: dict
    allow_unverified: bool
    unverified: tuple[str, ...] = ()

    @property
    def area(self) -> int:
        return self.rows * self.cols

    def index(self, row: int, col: int) -> int:
        return (row % self.rows) * self.cols + (col % self.cols)

    def coordinate(self, index: int) -> tuple[int, int]:
        return divmod(index, self.cols)

    def exact_cover_area(self, panels: int, accumulators: int,
                         substations: int, medium_poles: int) -> int:
        """Tiles consumed by a candidate build; compare against ``area``."""
        return (
            panels * self.solar.size**2
            + accumulators * self.accumulator.size**2
            + substations * self.substation.size**2
            + medium_poles * self.medium_pole.size**2
            + len(self.roboport_positions) * self.roboport.size**2
        )

    def summary(self) -> str:
        pa, pb, scale = self.power.integer_objective
        ratio = self.power.accumulator_ratio
        lines = [
            f"run                {self.name}",
            f"planet             {self.planet}",
            f"grid               {self.rows} x {self.cols} "
            f"({self.area} tiles, periodic={self.periodic})",
            f"qualities          " + ", ".join(
                f"{k}={v}" for k, v in sorted(self.qualities.items())
            ),
            f"kW per panel       {float(self.power.kw_per_panel):.6f}",
            f"kW per accumulator {float(self.power.kw_per_accumulator_effective):.6f}"
            + ("  (flow-limited from "
               f"{float(self.power.kw_per_accumulator):.6f})"
               if self.power.flow_is_binding else ""),
            f"N_a / N_p          {ratio} = {float(ratio):.6f}",
            f"integer objective  {scale}*z = min({pa}*Np, {pb}*(Na + "
            f"{self.power.roboport_substitution}*Nr))"
            + ("   [roboport credited as "
               f"{self.power.roboport_substitution} accumulators]"
               if self.power.roboport_substitution else ""),
            f"substation         {self.substation.size}x{self.substation.size} "
            f"supply {self.substation.supply_area} window "
            f"{self.substation.supply_window} wire {self.substation.wire_reach}",
            f"medium pole        {self.medium_pole.size}x{self.medium_pole.size} "
            f"supply {self.medium_pole.supply_area} window "
            f"{self.medium_pole.supply_window} wire {self.medium_pole.wire_reach}",
        ]
        if self.constraints.get("roboport_logistics"):
            lines.append(
                f"constraint         roboport logistics: grid fixed to "
                f"{ROBOPORT_LOGISTIC_AREA}x{ROBOPORT_LOGISTIC_AREA} cells, "
                f"{len(self.roboport_positions)} central roboport(s)"
            )
        if self.power.flow_is_binding:
            lines.append(
                f"FLOW-BOUND         accumulator empties in "
                f"{float(self.power.accumulator_capacity_kj / self.power.accumulator_output_flow_kw):.1f}s "
                f"but the cycle needs {float(self.power.storage_seconds):.1f}s of storage; "
                f"discharge rate is the binding limit"
            )
        if self.unverified:
            lines.append(
                f"UNVERIFIED         {len(self.unverified)} value(s) accepted on "
                f"trust: {', '.join(self.unverified)}"
            )
        return "\n".join(lines)


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------


def _read(path: Path) -> dict:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError:
        raise ConfigError(f"configuration file not found: {path}") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from None


def _quality_value(table: dict, quality: str, path: str) -> Value:
    if quality not in table:
        raise ConfigError(
            f"{path} has no entry for quality {quality!r}; "
            f"known tiers: {sorted(table)}"
        )
    return _as_value(table[quality], f"{path}.{quality}")


ROBOPORT_LOGISTIC_AREA = 50


def _check_roboport_logistics(config: "Config") -> None:
    """The roboport logistic area is exactly 50x50 tiles.

    Two roboports join one logistic network when their orange areas touch, so a
    50x50 tile carrying one central roboport is the only geometry whose copies
    link up and stack indefinitely in every direction. When a run declares
    ``constraints.roboport_logistics`` the grid is not a free parameter: it must
    be 50x50, or a whole number of 50x50 cells each with its own centred
    roboport.
    """
    side = ROBOPORT_LOGISTIC_AREA
    if config.rows % side or config.cols % side:
        raise ConfigError(
            f"constraints.roboport_logistics requires a grid that is a whole "
            f"number of {side}x{side} roboport logistic areas, but this run is "
            f"{config.rows}x{config.cols}. The roboport logistic area is "
            f"exactly {side}x{side}; only that pitch lets roboport networks "
            f"link up and tile indefinitely."
        )
    expected = (config.rows // side) * (config.cols // side)
    found = len(config.roboport_positions)
    if found != expected:
        raise ConfigError(
            f"constraints.roboport_logistics requires exactly one roboport per "
            f"{side}x{side} cell ({expected} for a {config.rows}x{config.cols} "
            f"grid), but roboports.positions lists {found}."
        )
    offset = (side - config.roboport.size) // 2
    wanted = {
        (cell_row * side + offset, cell_col * side + offset)
        for cell_row in range(config.rows // side)
        for cell_col in range(config.cols // side)
    }
    if set(config.roboport_positions) != wanted:
        raise ConfigError(
            f"constraints.roboport_logistics requires each roboport centred in "
            f"its {side}x{side} cell, i.e. positions {sorted(wanted)}, but got "
            f"{sorted(config.roboport_positions)}."
        )


def load(run_path: str | Path, *, overrides: dict | None = None) -> Config:
    """Load a run configuration and the game-data file it extends."""
    run_path = Path(run_path)
    run = _read(run_path)
    for key, value in (overrides or {}).items():
        section, _, leaf = key.partition(".")
        if not leaf:
            raise ConfigError(f"override {key!r} must look like section.key")
        run.setdefault(section, {})[leaf] = value

    extends = run.get("extends")
    if not extends:
        raise ConfigError(f"{run_path} must set `extends` to a game-data file")
    data = _read((run_path.parent / extends).resolve())

    if data.get("schema_version") != SCHEMA_VERSION:
        raise ConfigError(
            f"game data schema_version {data.get('schema_version')!r} != "
            f"{SCHEMA_VERSION}"
        )

    meta = run.get("run", {})
    allow = bool(meta.get("allow_unverified", False))
    unverified: list[str] = []

    def take(value: Value) -> float:
        if not value.verified:
            unverified.append(value.path)
        return value.require(allow)

    tiers = data["quality"]["tiers"]
    chosen = run.get("quality", {})
    qualities = {}
    for entity in ("solar_panel", "accumulator", "substation", "medium_pole", "roboport"):
        quality = chosen.get(entity, "normal")
        if quality not in tiers:
            raise ConfigError(
                f"quality.{entity} = {quality!r} is not one of {tiers}"
            )
        qualities[entity] = quality

    families = data["quality"]["multiplier"]

    def multiplier(family: str, entity: str) -> Fraction:
        if family not in families:
            raise ConfigError(
                f"entity {entity!r} refers to multiplier family {family!r}; "
                f"known families: {sorted(families)}"
            )
        quality = qualities[entity]
        return _exact(take(_quality_value(
            families[family], quality, f"quality.multiplier.{family}")))

    planet_name = str(meta.get("planet", "nauvis")).lower()
    planets = data.get("planet", {})
    if planet_name not in planets:
        raise ConfigError(
            f"run.planet = {planet_name!r} has no [planet.{planet_name}] table; "
            f"known planets: {sorted(planets)}"
        )
    cycle = planets[planet_name]
    field = lambda key: _as_value(cycle[key], f"planet.{planet_name}.{key}")
    day = _exact(take(field("day_duration_s")))
    eta = _exact(take(field("eta_bar")))
    c_on = _exact(take(field("c_on")))
    solar_multiplier = _exact(take(field("solar_multiplier")))
    if day <= 0 or eta <= 0 or c_on <= 0 or solar_multiplier <= 0:
        raise ConfigError(
            f"planet {planet_name!r} has day_duration_s={float(day)}, "
            f"eta_bar={float(eta)}, c_on={float(c_on)}, "
            f"solar_multiplier={float(solar_multiplier)}; all must be positive. "
            f"Fill in the confirmed values in the game-data file."
        )

    solar_data = data["entity"]["solar_panel"]
    accum_data = data["entity"]["accumulator"]
    robo_data = data["entity"]["roboport"]

    panel_power = _exact(
        take(_as_value(solar_data["base_power_kw"], "entity.solar_panel.base_power_kw"))
    ) * multiplier(solar_data.get("power_multiplier", "default"), "solar_panel") \
        * solar_multiplier

    accum_capacity = _exact(
        take(_as_value(accum_data["base_capacity_kj"],
                       "entity.accumulator.base_capacity_kj"))
    ) * multiplier(
        accum_data.get("capacity_multiplier", "accumulator_capacity"), "accumulator"
    )

    flow_family = accum_data.get("flow_multiplier", "default")
    output_flow = _exact(
        take(_as_value(accum_data["base_output_flow_kw"],
                       "entity.accumulator.base_output_flow_kw"))
    ) * multiplier(flow_family, "accumulator")

    power = PowerModel(
        kw_per_panel=eta * panel_power,
        kw_per_accumulator=accum_capacity / (day * c_on),
        roboport_substitution=_exact(float(
            run.get("roboports", {}).get(
                "accumulator_substitution",
                robo_data.get("accumulator_substitution", 0.0))
        )),
        accumulator_capacity_kj=accum_capacity,
        accumulator_output_flow_kw=output_flow,
        storage_seconds=day * c_on,
    )
    if power.kw_per_panel <= 0 or power.kw_per_accumulator <= 0:
        raise ConfigError(
            "derived power is non-positive; a quality multiplier or a base "
            "power/capacity is still zero in the game-data file"
        )

    def distributor(key: str) -> Distributor:
        entity = data["entity"][key]
        quality = qualities[key]
        supply = int(take(_quality_value(
            entity["supply_area"], quality, f"entity.{key}.supply_area")))
        reach = take(_quality_value(
            entity["wire_reach"], quality, f"entity.{key}.wire_reach"))
        if supply <= 0 or reach <= 0:
            raise ConfigError(
                f"entity.{key} at quality {quality!r} has supply_area={supply} "
                f"wire_reach={reach}; fill in the confirmed values"
            )
        built = Distributor(
            name=key,
            size=int(entity["size"]),
            wire_offset=float(entity["wire_offset"]),
            supply_area=supply,
            wire_reach=float(reach),
            quality=quality,
        )
        built.supply_window  # validate parity now, not at model build time
        return built

    grid = run.get("grid", {})
    rows = int(grid.get("rows", grid.get("size", 50)))
    cols = int(grid.get("cols", grid.get("size", rows)))
    if rows <= 0 or cols <= 0:
        raise ConfigError("grid.rows and grid.cols must be positive")

    positions = tuple(
        (int(r), int(c)) for r, c in run.get("roboports", {}).get("positions", [])
    )
    for r, c in positions:
        if not (0 <= r < rows and 0 <= c < cols):
            raise ConfigError(f"roboport position ({r}, {c}) is outside the grid")

    config = Config(
        name=str(meta.get("name", run_path.stem)),
        planet=planet_name,
        rows=rows,
        cols=cols,
        periodic=bool(grid.get("periodic", True)),
        qualities=qualities,
        solar=Building("solar_panel", int(solar_data["size"])),
        accumulator=Building("accumulator", int(accum_data["size"])),
        roboport=Building("roboport", int(robo_data["size"])),
        substation=distributor("substation"),
        medium_pole=distributor("medium_pole"),
        power=power,
        roboport_positions=positions,
        network=dict(run.get("network", {})),
        targets={k: int(v) for k, v in run.get("targets", {}).items()},
        solver=dict(run.get("solver", {})),
        constraints=dict(run.get("constraints", {})),
        allow_unverified=allow,
        unverified=tuple(dict.fromkeys(unverified)),
    )
    if config.constraints.get("roboport_logistics"):
        _check_roboport_logistics(config)
    return config


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Validate a run configuration and print its derived model."
    )
    parser.add_argument("config", type=Path)
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="SECTION.KEY=VALUE",
        help="override a run setting, e.g. --set solver.workers=8",
    )
    args = parser.parse_args(argv)

    overrides = {}
    for item in args.set:
        key, _, raw = item.partition("=")
        if not raw:
            parser.error(f"--set {item!r} must be SECTION.KEY=VALUE")
        try:
            parsed = tomllib.loads(f"v = {raw}")["v"]
        except tomllib.TOMLDecodeError:
            parsed = raw
        overrides[key] = parsed

    try:
        print(load(args.config, overrides=overrides).summary())
    except ConfigError as error:
        print(f"configuration error:\n{error}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
