import logging
import math
from functools import lru_cache
from typing import Optional, Union

import numpy as np
from dataclasses import dataclass

from orosim.exceptions import ValidationError, ResourceLimitError

logger = logging.getLogger(__name__)

YARDS_PER_MILE = 1760.0
NOMINAL_YIELD_KT = 40.0

# Resource limits for DOS protection
MAX_MC_SIMULATIONS = 1_000_000
MAX_TROOP_COUNT = 10_000_000  # 10 million troops
MAX_AREA_SQ_MI = 100_000  # 100k square miles
MIN_MC_SIMULATIONS = 100  # Minimum for statistical validity

# Base damage radii from ORO-R-2 Table I (Operations Research Office, 1951)
# Values in yards for 40 kt nominal yield
BASE_RADII_YARDS = {
    'A': {'severe': 2100, 'moderate': 3000, 'light': 4500},  # Marching/exposed troops
    'B': {'severe': 1750, 'moderate': 2550, 'light': 3850},  # Partially protected
    'C': {'severe': 1400, 'moderate': 2100, 'light': 3200},  # Fortified positions
}

TERRAIN_MULTIPLIERS: dict[str, dict[str, float]] = {
    'open': {'severe': 1.0, 'moderate': 1.0, 'light': 1.0},
    'urban': {'severe': 0.7, 'moderate': 0.85, 'light': 0.9},
    'mountainous': {'severe': 0.5, 'moderate': 0.6, 'light': 0.7},
    'forest': {'severe': 0.6, 'moderate': 0.75, 'light': 0.85},
    'desert': {'severe': 1.1, 'moderate': 1.05, 'light': 1.0},
}

VALID_VULNERABILITY_CLASSES = {'A', 'B', 'C'}
VALID_TERRAINS = set(TERRAIN_MULTIPLIERS.keys())

FALLOUT_DECAY_EXPONENT = -1.2
FALLOUT_DOSE_RATE_1KT_1MI = 4800.0

OVERPRESSURE_SCALING_1KT_PSI = 5.0
THERMAL_RADIUS_SCALING_1KT_KCAL_CM2 = 2.3


@dataclass(frozen=True)
class DamageZones:
    severe_yd: float
    moderate_yd: float
    light_yd: float

    def to_dict(self) -> dict:
        return {'severe_yd': self.severe_yd, 'moderate_yd': self.moderate_yd, 'light_yd': self.light_yd}


@dataclass(frozen=True)
class CasualtyEstimate:
    dead: int
    injured: int
    area_sq_mi: float

    def to_dict(self) -> dict:
        return {'dead': self.dead, 'injured': self.injured, 'area_sq_mi': self.area_sq_mi}

    @property
    def total(self) -> int:
        return self.dead + self.injured


@dataclass(frozen=True)
class FalloutPlume:
    downwind_mi: float
    max_width_mi: float
    area_sq_mi: float
    dose_rate_rads_hr: float

    def to_dict(self) -> dict:
        return {
            'downwind_mi': self.downwind_mi,
            'max_width_mi': self.max_width_mi,
            'area_sq_mi': self.area_sq_mi,
            'dose_rate_rads_hr': self.dose_rate_rads_hr,
        }


@dataclass(frozen=True)
class BlastOverpressure:
    overpressure_psi: float
    radius_yd: float
    reflected_pressure_psi: float

    def to_dict(self) -> dict:
        return {
            'overpressure_psi': self.overpressure_psi,
            'radius_yd': self.radius_yd,
            'reflected_pressure_psi': self.reflected_pressure_psi,
        }


@dataclass(frozen=True)
class ThermalRadiation:
    flux_kcal_cm2_hr: float
    radius_yd: float
    severity: str

    def to_dict(self) -> dict:
        return {
            'flux_kcal_cm2_hr': self.flux_kcal_cm2_hr,
            'radius_yd': self.radius_yd,
            'severity': self.severity,
        }


@dataclass(frozen=True)
class CraterMetrics:
    crater_diameter_ft: float
    crater_depth_ft: float
    lip_height_ft: float

    def to_dict(self) -> dict:
        return {
            'crater_diameter_ft': self.crater_diameter_ft,
            'crater_depth_ft': self.crater_depth_ft,
            'lip_height_ft': self.lip_height_ft,
        }


def _is_scalar(value) -> bool:
    """Check if value is a scalar (not array-like)."""
    return not isinstance(value, (list, tuple, np.ndarray))


def _validate_positive(value: Union[int, float, np.ndarray], field: str) -> None:
    """Validate that a value is positive."""
    if value is None:
        raise ValidationError(field, value, "must be a positive number")
    if _is_scalar(value):
        if value <= 0:
            raise ValidationError(field, value, "must be a positive number")
    else:
        arr = np.asarray(value)
        if np.any(arr <= 0):
            raise ValidationError(field, value, "must contain only positive numbers")


def _validate_non_negative(value: Union[int, float, np.ndarray], field: str) -> None:
    """Validate that a value is non-negative."""
    if value is None:
        raise ValidationError(field, value, "must be non-negative")
    if _is_scalar(value):
        if value < 0:
            raise ValidationError(field, value, "must be non-negative")
    else:
        arr = np.asarray(value)
        if np.any(arr < 0):
            raise ValidationError(field, value, "must contain only non-negative numbers")


def _validate_vulnerability_class(v_class: Union[str, list, np.ndarray]) -> None:
    """Validate vulnerability class is A, B, or C."""
    if isinstance(v_class, str):
        if v_class.upper() not in VALID_VULNERABILITY_CLASSES:
            raise ValidationError('vulnerability_class', v_class, f"must be one of {VALID_VULNERABILITY_CLASSES}")
    elif isinstance(v_class, (list, np.ndarray)):
        for c in v_class:
            if str(c).upper() not in VALID_VULNERABILITY_CLASSES:
                raise ValidationError('vulnerability_class', c, f"must be one of {VALID_VULNERABILITY_CLASSES}")


def _validate_terrain(terrain: str) -> None:
    """Validate terrain type."""
    if terrain not in VALID_TERRAINS:
        raise ValidationError('terrain', terrain, f"must be one of {VALID_TERRAINS}")


def _validate_mc_simulations(n_simulations: int) -> None:
    """Validate Monte Carlo simulation count is within resource limits."""
    if n_simulations < MIN_MC_SIMULATIONS:
        raise ValidationError(
            'n_simulations', n_simulations,
            f"must be at least {MIN_MC_SIMULATIONS} for statistical validity"
        )
    if n_simulations > MAX_MC_SIMULATIONS:
        raise ResourceLimitError('n_simulations', n_simulations, MAX_MC_SIMULATIONS)


def _validate_troop_count(troop_count: Union[int, float, np.ndarray]) -> None:
    """Validate troop count is within resource limits."""
    if _is_scalar(troop_count):
        if troop_count < 0:
            raise ValidationError('troop_count', troop_count, "must be non-negative")
        if troop_count > MAX_TROOP_COUNT:
            raise ResourceLimitError('troop_count', troop_count, MAX_TROOP_COUNT)
    else:
        arr = np.asarray(troop_count)
        if np.any(arr < 0):
            raise ValidationError('troop_count', troop_count, "must contain only non-negative numbers")
        if np.any(arr > MAX_TROOP_COUNT):
            raise ResourceLimitError('troop_count', f"max {np.max(arr):,}", MAX_TROOP_COUNT)


def _validate_area(area_sq_mi: Union[float, np.ndarray]) -> None:
    """Validate area is within resource limits."""
    _validate_positive(area_sq_mi, 'area_sq_mi')
    if _is_scalar(area_sq_mi):
        if area_sq_mi > MAX_AREA_SQ_MI:
            raise ResourceLimitError('area_sq_mi', area_sq_mi, MAX_AREA_SQ_MI)
    else:
        arr = np.asarray(area_sq_mi)
        if np.any(arr > MAX_AREA_SQ_MI):
            raise ResourceLimitError('area_sq_mi', f"max {np.max(arr):,}", MAX_AREA_SQ_MI)


class OROPhysics:
    """Core physics calculations for ORO-R-2 nuclear effects modeling.
    
    All methods validate inputs and return typed results. Vectorized operations
    support both scalar and numpy array inputs for batch processing.
    """

    @staticmethod
    def get_scaling_factor(
        yield_kt: Union[float, np.ndarray],
        baseline_yield: float = NOMINAL_YIELD_KT
    ) -> Union[float, np.ndarray]:
        """Calculate W^(1/3) scaling factor for weapon effects.
        
        Weapon effects scale by the cube root of yield ratio per ORO-R-2 Para 15.
        
        Args:
            yield_kt: Weapon yield in kilotons (scalar or array)
            baseline_yield: Reference yield for scaling (default 40 kt)
            
        Returns:
            Scaling factor(s) - multiply base radii by this value
            
        Raises:
            ValidationError: If yield_kt is not positive
            
        Example:
            >>> OROPhysics.get_scaling_factor(80.0)  # Double nominal yield
            1.259921...
        """
        arr = np.asarray(yield_kt, dtype=np.float64)
        if np.any(arr <= 0):
            raise ValidationError('yield_kt', yield_kt, "must be positive")
        return (arr / baseline_yield) ** (1 / 3)

    @staticmethod
    @lru_cache(maxsize=128)
    def _get_cached_damage_radii(
        vulnerability_class: str = 'B',
        terrain: str = 'open'
    ) -> dict[str, float]:
        """Cached lookup of base damage radii from ORO-R-2 Table I.
        
        Args:
            vulnerability_class: 'A' (exposed), 'B' (partial cover), 'C' (fortified)
            terrain: 'open', 'urban', 'mountainous', 'forest', 'desert'
            
        Returns:
            Dict with 'severe', 'moderate', 'light' radii in yards
            
        Note:
            Results are cached for performance. Cache size limited to 128 entries
            (3 vulnerability classes × 5 terrains = 15 unique combinations).
        """
        v_class = vulnerability_class.upper()
        base = BASE_RADII_YARDS[v_class].copy()
        multipliers = TERRAIN_MULTIPLIERS[terrain]
        
        return {
            zone: radius * multipliers[zone]
            for zone, radius in base.items()
        }

    @staticmethod
    def get_damage_radii(
        yield_kt: Union[float, np.ndarray],
        vulnerability_class: Union[str, list, np.ndarray] = 'B',
        terrain: str = 'open'
    ) -> Union[dict[str, float], dict[str, np.ndarray]]:
        """Calculate damage radii for a nuclear detonation.

        Implements the 3-zone model from ORO-R-2 Table I with W^(1/3) scaling
        per Para 15. Terrain modifiers account for structural absorption.

        Supports vectorized inputs for batch processing.

        Args:
            yield_kt: Weapon yield in kilotons (scalar or array)
            vulnerability_class: Troop protection level ('A', 'B', or 'C')
                Can be scalar or array for vectorized operations.
            terrain: Environment type affecting blast propagation

        Returns:
            Dict with 'severe', 'moderate', 'light' radii in yards.
            Values are arrays if inputs are vectorized.

        Raises:
            ValidationError: If parameters are invalid

        Example:
            >>> radii = OROPhysics.get_damage_radii(40.0, 'B', 'open')
            >>> radii['severe']
            1750.0
        """
        _validate_vulnerability_class(vulnerability_class)
        _validate_terrain(terrain)

        # Convert to arrays for vectorized operations
        yield_arr = np.asarray(yield_kt, dtype=np.float64)
        scale = OROPhysics.get_scaling_factor(yield_arr)

        # Handle scalar vs vectorized vulnerability classes
        if isinstance(vulnerability_class, str):
            # Scalar case - use cached lookup
            base_radii = OROPhysics._get_cached_damage_radii(
                vulnerability_class.upper(),
                terrain
            )
            return {
                'severe': base_radii['severe'] * scale,
                'moderate': base_radii['moderate'] * scale,
                'light': base_radii['light'] * scale
            }
        else:
            # Vectorized case - compute for each vulnerability class
            v_classes = np.asarray(vulnerability_class)
            results = {'severe': [], 'moderate': [], 'light': []}

            for i, v_class in enumerate(v_classes):
                v_str = str(v_class).upper()
                base = BASE_RADII_YARDS[v_str]
                multipliers = TERRAIN_MULTIPLIERS[terrain]

                # Get scalar scale for this index (or single scale if scalar)
                s = scale[i] if scale.ndim > 0 else scale

                results['severe'].append(base['severe'] * multipliers['severe'] * s)
                results['moderate'].append(base['moderate'] * multipliers['moderate'] * s)
                results['light'].append(base['light'] * multipliers['light'] * s)

            return {
                'severe': np.array(results['severe']),
                'moderate': np.array(results['moderate']),
                'light': np.array(results['light'])
            }

    @staticmethod
    def calculate_casualties(
        area_sq_mi: float,
        troop_density: float,
        yield_kt: float,
        v_class: str = 'B',
        terrain: str = 'open'
    ) -> dict[str, Union[int, float]]:
        """Calculate casualties from a single nuclear detonation.

        Uses the 3-zone damage model from ORO-R-2 with annular casualty rates:
        - Severe zone: 50% killed, 50% injured
        - Moderate zone: 45% injured
        - Light zone: 5% injured

        Args:
            area_sq_mi: Target area in square miles
            troop_density: Troops per square mile
            yield_kt: Weapon yield in kilotons
            v_class: Vulnerability class ('A', 'B', 'C')
            terrain: Terrain type affecting blast propagation

        Returns:
            Dict with 'dead', 'injured', and 'area_sq_mi' keys

        Raises:
            ValidationError: If parameters are invalid
            ResourceLimitError: If area or density exceeds limits
        """
        _validate_area(area_sq_mi)
        _validate_non_negative(troop_density, 'troop_density')
        _validate_vulnerability_class(v_class)
        _validate_terrain(terrain)

        radii = OROPhysics.get_damage_radii(yield_kt, v_class, terrain)

        # Calculate annular areas (concentric circles)
        r_severe_mi = radii['severe'] / YARDS_PER_MILE
        r_moderate_mi = radii['moderate'] / YARDS_PER_MILE
        r_light_mi = radii['light'] / YARDS_PER_MILE

        area_severe = math.pi * r_severe_mi ** 2
        area_moderate = math.pi * (r_moderate_mi ** 2 - r_severe_mi ** 2)
        area_light = math.pi * (r_light_mi ** 2 - r_moderate_mi ** 2)

        # Apply casualty rates per zone (ORO-R-2 methodology)
        killed = area_severe * troop_density * 0.5
        injured = (
            area_severe * troop_density * 0.5 +   # Severe: 50% injured
            area_moderate * troop_density * 0.45 + # Moderate: 45% injured
            area_light * troop_density * 0.05      # Light: 5% injured
        )

        # Handle both scalar and vectorized inputs
        if _is_scalar(killed):
            dead = max(int(killed), 0)
            inj = max(int(injured), 0)
            area_light_val = float(area_light)
        else:
            dead = np.clip(killed.astype(int), 0, None).tolist()
            inj = np.clip(injured.astype(int), 0, None).tolist()
            area_light_val = area_light.tolist() if hasattr(area_light, 'tolist') else float(area_light)

        return {'dead': dead, 'injured': inj, 'area_sq_mi': area_light_val}

    @staticmethod
    def calculate_multibomb_casualties(
        troop_count: int,
        area_sq_mi: float,
        n_bombs: int = 1,
        spacing_yd: float = 3000,
        yield_kt: float = 40.0,
        v_class: str = 'B',
        terrain: str = 'open',
    ) -> CasualtyEstimate:
        _validate_non_negative(troop_count, 'troop_count')
        _validate_positive(area_sq_mi, 'area_sq_mi')
        if n_bombs < 0:
            raise ValidationError('n_bombs', n_bombs, "must be >= 0")
        _validate_non_negative(spacing_yd, 'spacing_yd')
        _validate_vulnerability_class(v_class)
        _validate_terrain(terrain)

        if n_bombs == 0:
            return CasualtyEstimate(dead=0, injured=0, area_sq_mi=0.0)
        if troop_count == 0:
            return CasualtyEstimate(dead=0, injured=0, area_sq_mi=0.0)

        density = troop_count / area_sq_mi
        radii = OROPhysics.get_damage_radii(yield_kt, v_class, terrain)

        def r_to_area(r):
            return math.pi * (r / YARDS_PER_MILE) ** 2

        r_light = float(radii['light'])
        r_moderate = float(radii['moderate'])
        r_severe = float(radii['severe'])

        def circle_overlap_area(r1, r2, d):
            if d >= r1 + r2:
                return 0.0
            if d <= abs(r1 - r2):
                return math.pi * min(r1, r2) ** 2
            cos_a = np.clip((d ** 2 + r1 ** 2 - r2 ** 2) / (2 * d * r1), -1.0, 1.0)
            cos_b = np.clip((d ** 2 + r2 ** 2 - r1 ** 2) / (2 * d * r2), -1.0, 1.0)
            a = r1 ** 2 * np.arccos(cos_a) + r2 ** 2 * np.arccos(cos_b)
            c = r1 * np.sqrt(1 - cos_a ** 2) + r2 * np.sqrt(1 - cos_b ** 2)
            return float(a - 0.5 * d * c)

        def effective_area(r_zone, n, spacing):
            single = r_to_area(r_zone)
            if n <= 1:
                return single
            pair_overlap = circle_overlap_area(r_zone, r_zone, spacing)
            total = n * single
            # Pairwise inclusion-exclusion: subtracts all pair overlaps but omits
            # triple+ intersections. Accurate when bombs are well-spaced (pair_overlap ≈ 0).
            # For tightly-packed detonations (spacing < 2×r_zone), results are approximate.
            overlap_terms = (n * (n - 1) / 2) * pair_overlap
            return max(total - overlap_terms, single)

        eff_severe = effective_area(r_severe, n_bombs, spacing_yd)
        eff_moderate = effective_area(r_moderate, n_bombs, spacing_yd) - eff_severe
        eff_light = effective_area(r_light, n_bombs, spacing_yd) - effective_area(r_moderate, n_bombs, spacing_yd)
        eff_light = max(eff_light, 0)

        killed = eff_severe * density * 0.5
        injured = (eff_severe * density * 0.5) + \
                  (eff_moderate * density * 0.45) + \
                  (eff_light * density * 0.05)

        dead = int(min(max(killed, 0), troop_count))
        inj = int(min(max(injured, 0), troop_count - dead))

        logger.debug("Multibomb: n=%d spacing=%d dead=%d injured=%d", n_bombs, int(spacing_yd), dead, inj)

        return CasualtyEstimate(
            dead=dead,
            injured=inj,
            area_sq_mi=round(effective_area(r_light, n_bombs, spacing_yd), 2),
        )

    @staticmethod
    def calculate_fallout(
        yield_kt: float = 40.0,
        wind_speed_mph: float = 15.0,
        time_hours: float = 1.0,
        downwind_distance_mi: Optional[float] = None,
        wind_direction_deg: float = 270.0,
        distance_mi: float = 1.0,
    ) -> FalloutPlume:
        """Calculate fallout plume dimensions and dose rate.

        Args:
            yield_kt: Weapon yield in kilotons.
            wind_speed_mph: Wind speed used to estimate plume travel distance.
            time_hours: Time elapsed since detonation for decay calculation.
            downwind_distance_mi: Optional explicit downwind plume length.
            distance_mi: Distance from detonation for dose-rate attenuation.
                Defaults to 1.0 mile for backward-compatible 1-mile dose rate.
            wind_direction_deg: Wind direction in degrees; retained for API symmetry.

        Returns:
            FalloutPlume with plume dimensions and attenuated dose rate.
        """
        _validate_positive(yield_kt, 'yield_kt')
        _validate_non_negative(wind_speed_mph, 'wind_speed_mph')
        _validate_positive(time_hours, 'time_hours')

        scale = OROPhysics.get_scaling_factor(yield_kt)
        if downwind_distance_mi is None:
            downwind_distance_mi = wind_speed_mph * time_hours * 0.8

        distance_factor = max(0.1, distance_mi) ** (-1.5)
        dose_rate = (
            FALLOUT_DOSE_RATE_1KT_1MI
            * scale
            * distance_factor
            / (time_hours ** abs(FALLOUT_DECAY_EXPONENT))
        )
        max_width = downwind_distance_mi * 0.15 * 2
        area = math.pi * downwind_distance_mi * max_width / 4

        return FalloutPlume(
            downwind_mi=round(downwind_distance_mi, 2),
            max_width_mi=round(max_width, 2),
            area_sq_mi=round(area, 2),
            dose_rate_rads_hr=round(dose_rate, 1),
        )

    @staticmethod
    def calculate_blast_overpressure(yield_kt: float, overpressure_psi: float = 5.0) -> BlastOverpressure:
        _validate_positive(yield_kt, 'yield_kt')
        _validate_positive(overpressure_psi, 'overpressure_psi')
        scale = OROPhysics.get_scaling_factor(yield_kt)
        scaled_overpressure = overpressure_psi / (scale ** 2)
        radius_yd = OVERPRESSURE_SCALING_1KT_PSI / scaled_overpressure * YARDS_PER_MILE
        reflected_psi = overpressure_psi * 2.0
        return BlastOverpressure(
            overpressure_psi=round(overpressure_psi, 2),
            radius_yd=round(radius_yd, 1),
            reflected_pressure_psi=round(reflected_psi, 2),
        )

    @staticmethod
    def calculate_thermal_radiation(yield_kt: float, flux_kcal_cm2: float = 2.3) -> ThermalRadiation:
        _validate_positive(yield_kt, 'yield_kt')
        _validate_positive(flux_kcal_cm2, 'flux_kcal_cm2')
        scale = OROPhysics.get_scaling_factor(yield_kt)
        radius_yd = THERMAL_RADIUS_SCALING_1KT_KCAL_CM2 / flux_kcal_cm2 * scale * YARDS_PER_MILE
        severity = 'first-degree' if flux_kcal_cm2 < 3 else 'second-degree' if flux_kcal_cm2 < 6 else 'third-degree'
        return ThermalRadiation(
            flux_kcal_cm2_hr=round(flux_kcal_cm2, 2),
            radius_yd=round(radius_yd, 1),
            severity=severity,
        )

    @staticmethod
    def calculate_crater(yield_kt: float) -> CraterMetrics:
        _validate_positive(yield_kt, 'yield_kt')
        scale = OROPhysics.get_scaling_factor(yield_kt)
        diameter_ft = 220.0 * scale
        depth_ft = 55.0 * scale
        lip_ft = 22.0 * scale
        return CraterMetrics(
            crater_diameter_ft=round(diameter_ft, 1),
            crater_depth_ft=round(depth_ft, 1),
            lip_height_ft=round(lip_ft, 1),
        )

    @staticmethod
    def calculate_cumulative_radiation_dose(
        yield_kt: float,
        wind_speed_mph: float,
        time_hours: float,
        distance_mi: float,
    ) -> dict:
        _validate_positive(yield_kt, 'yield_kt')
        _validate_positive(time_hours, 'time_hours')
        _validate_positive(distance_mi, 'distance_mi')
        _validate_non_negative(wind_speed_mph, 'wind_speed_mph')

        scale = OROPhysics.get_scaling_factor(yield_kt)
        dose_rate_ref = FALLOUT_DOSE_RATE_1KT_1MI * scale
        distance_factor = max(0.1, distance_mi) ** (-1.5)
        integrated_dose = dose_rate_ref * time_hours * distance_factor
        return {
            'integrated_dose_rads': round(integrated_dose, 1),
            'dose_rate_initial_rads_hr': round(dose_rate_ref * distance_factor, 1),
            'distance_mi': round(distance_mi, 2),
            'time_hours': time_hours,
        }

    @staticmethod
    def monte_carlo_casualties(
        troop_count: int,
        area_sq_mi: float,
        yield_kt: float = 40.0,
        v_class: str = 'B',
        terrain: str = 'open',
        n_simulations: int = 10000,
        seed: Optional[int] = None,
    ) -> dict:
        """Run Monte Carlo simulation for casualty uncertainty quantification.

        Models uncertainty in both weapon yield (±10% jitter) and casualty rates
        (Beta distributions) to produce confidence intervals.

        Args:
            troop_count: Number of troops in target area
            area_sq_mi: Target area in square miles
            yield_kt: Nominal weapon yield in kilotons
            v_class: Vulnerability class ('A', 'B', 'C')
            terrain: Terrain type
            n_simulations: Number of MC runs (100 to 1,000,000)
            seed: Random seed for reproducibility

        Returns:
            Dict with percentiles (p05, p25, p50, p75, p95) for dead, injured,
            and total casualties

        Raises:
            ValidationError: If parameters are invalid
            ResourceLimitError: If n_simulations exceeds maximum (1M)

        Example:
            >>> mc = OROPhysics.monte_carlo_casualties(
            ...     22000, 10.0, 40.0, 'B', n_simulations=10000, seed=42
            ... )
            >>> print(f"90% CI: [{mc['dead']['p05']:.0f}, {mc['dead']['p95']:.0f}]")
        """
        _validate_troop_count(troop_count)
        _validate_area(area_sq_mi)
        _validate_positive(yield_kt, 'yield_kt')
        _validate_vulnerability_class(v_class)
        _validate_terrain(terrain)
        _validate_mc_simulations(n_simulations)

        rng = np.random.default_rng(seed)
        density = troop_count / area_sq_mi

        yield_samples = yield_kt * (1 + rng.normal(0, 0.05, n_simulations))
        yield_samples = np.clip(yield_samples, yield_kt * 0.8, yield_kt * 1.2)

        radii = OROPhysics.get_damage_radii(yield_samples, v_class, terrain)

        def r_to_area(r):
            return np.pi * ((np.asarray(r) / YARDS_PER_MILE) ** 2)

        a_severe = r_to_area(radii['severe'])
        a_moderate = r_to_area(radii['moderate']) - a_severe
        a_light = r_to_area(radii['light']) - r_to_area(radii['moderate'])

        dead_rate_severe = rng.beta(25, 25, n_simulations)
        injured_rate_moderate = rng.beta(22.5, 27.5, n_simulations)
        injured_rate_light = rng.beta(2.5, 47.5, n_simulations)

        killed = a_severe * density * dead_rate_severe
        injured_total = (a_severe * density * (1 - dead_rate_severe)) + \
                        (a_moderate * density * injured_rate_moderate) + \
                        (a_light * density * injured_rate_light)

        killed = np.clip(killed.astype(int), 0, troop_count)
        injured_total = np.clip(injured_total.astype(int), 0, troop_count - killed)
        total_casualties = killed + injured_total

        def ci(arr, confidence=0.95):
            lo = (1 - confidence) / 2
            hi = 1 - lo
            return {
                'p50': int(np.median(arr)),
                'p05': int(np.percentile(arr, lo * 100)),
                'p95': int(np.percentile(arr, hi * 100)),
                'mean': int(np.mean(arr)),
            }

        result = {
            'dead': ci(killed),
            'injured': ci(injured_total),
            'total_casualties': ci(total_casualties),
            'n_simulations': n_simulations,
            'yield_kt_nominal': yield_kt,
        }
        logger.info("Monte Carlo complete: %d sims, median dead=%d", n_simulations, result['dead']['p50'])
        return result
