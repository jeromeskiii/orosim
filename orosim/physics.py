import logging
import math
import numpy as np
from dataclasses import dataclass
from typing import Optional

from orosim.exceptions import ValidationError

logger = logging.getLogger(__name__)

YARDS_PER_MILE = 1760.0
NOMINAL_YIELD_KT = 40.0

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


def _validate_positive(value, field: str) -> None:
    if value is None or (isinstance(value, (int, float)) and value <= 0):
        raise ValidationError(field, value, "must be a positive number")


def _validate_non_negative(value, field: str) -> None:
    if value is None or (isinstance(value, (int, float)) and value < 0):
        raise ValidationError(field, value, "must be non-negative")


def _validate_vulnerability_class(v_class) -> None:
    if isinstance(v_class, str):
        if v_class.upper() not in VALID_VULNERABILITY_CLASSES:
            raise ValidationError('vulnerability_class', v_class, f"must be one of {VALID_VULNERABILITY_CLASSES}")
    elif isinstance(v_class, (list, np.ndarray)):
        for c in v_class:
            if str(c).upper() not in VALID_VULNERABILITY_CLASSES:
                raise ValidationError('vulnerability_class', c, f"must be one of {VALID_VULNERABILITY_CLASSES}")


def _validate_terrain(terrain: str) -> None:
    if terrain not in VALID_TERRAINS:
        raise ValidationError('terrain', terrain, f"must be one of {VALID_TERRAINS}")


class OROPhysics:

    @staticmethod
    def get_scaling_factor(yield_kt, baseline_yield=NOMINAL_YIELD_KT):
        arr = np.asarray(yield_kt, dtype=np.float64)
        if np.any(arr <= 0):
            raise ValidationError('yield_kt', yield_kt, "must be positive")
        return (arr / baseline_yield) ** (1 / 3)

    @staticmethod
    def get_damage_radii(yield_kt, vulnerability_class='B', terrain='open'):
        _validate_vulnerability_class(vulnerability_class)
        _validate_terrain(terrain)

        baselines = np.array([
            [2100, 3250, 4300],
            [1750, 2550, 3850],
            [1400, 2000, 3150],
        ])
        class_map = {'A': 0, 'B': 1, 'C': 2}
        tm = TERRAIN_MULTIPLIERS[terrain]
        tm_arr = np.array([tm['severe'], tm['moderate'], tm['light']])

        if isinstance(vulnerability_class, str):
            idx = class_map.get(vulnerability_class.upper(), 1)
            selected = baselines[idx] * tm_arr
        else:
            indices = [class_map.get(str(c).upper(), 1) for c in vulnerability_class]
            selected = baselines[indices] * tm_arr
            if selected.ndim > 1:
                selected = selected.T

        scale = OROPhysics.get_scaling_factor(yield_kt)

        return {'severe': selected[0] * scale, 'moderate': selected[1] * scale, 'light': selected[2] * scale}

    @staticmethod
    def calculate_casualties(area_sq_mi, troop_density, yield_kt, v_class='B', terrain='open'):
        _validate_positive(area_sq_mi, 'area_sq_mi')
        _validate_non_negative(troop_density, 'troop_density')
        _validate_vulnerability_class(v_class)
        _validate_terrain(terrain)

        radii = OROPhysics.get_damage_radii(yield_kt, v_class, terrain)
        area_light_tmp = np.asarray(radii['light']) / YARDS_PER_MILE
        area_severe = np.pi * (np.asarray(radii['severe']) / YARDS_PER_MILE) ** 2
        area_moderate = np.pi * (np.asarray(radii['moderate']) / YARDS_PER_MILE) ** 2 - area_severe
        area_light = np.pi * area_light_tmp ** 2 - np.pi * (np.asarray(radii['moderate']) / YARDS_PER_MILE) ** 2

        killed = area_severe * troop_density * 0.5
        injured = (area_severe * troop_density * 0.5) + \
                  (area_moderate * troop_density * 0.45) + \
                  (area_light * troop_density * 0.05)

        killed_arr = np.asarray(killed)
        injured_arr = np.asarray(injured)

        if killed_arr.ndim == 0:
            dead = int(np.maximum(float(killed_arr), 0))
            inj = int(np.maximum(float(injured_arr), 0))
        else:
            dead = np.clip(killed_arr.astype(int), 0, None)
            inj = np.clip(injured_arr.astype(int), 0, None)

        light_area = math.pi * ((radii['light'] / YARDS_PER_MILE) ** 2)
        light_area_val = float(light_area) if np.ndim(light_area) == 0 else float(light_area[0])

        return {'dead': dead, 'injured': inj, 'area_sq_mi': light_area_val}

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
        _validate_positive(troop_count, 'troop_count')
        _validate_positive(area_sq_mi, 'area_sq_mi')
        if n_bombs < 0:
            raise ValidationError('n_bombs', n_bombs, "must be >= 0")
        _validate_non_negative(spacing_yd, 'spacing_yd')
        _validate_vulnerability_class(v_class)
        _validate_terrain(terrain)

        if n_bombs == 0:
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
    ) -> FalloutPlume:
        _validate_positive(yield_kt, 'yield_kt')
        _validate_non_negative(wind_speed_mph, 'wind_speed_mph')
        _validate_positive(time_hours, 'time_hours')

        scale = OROPhysics.get_scaling_factor(yield_kt)
        if downwind_distance_mi is None:
            downwind_distance_mi = wind_speed_mph * time_hours * 0.8

        dose_rate = FALLOUT_DOSE_RATE_1KT_1MI * scale / (time_hours ** abs(FALLOUT_DECAY_EXPONENT))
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
        _validate_positive(troop_count, 'troop_count')
        _validate_positive(area_sq_mi, 'area_sq_mi')
        _validate_positive(yield_kt, 'yield_kt')
        _validate_vulnerability_class(v_class)
        _validate_terrain(terrain)
        if n_simulations < 100:
            raise ValidationError('n_simulations', n_simulations, "must be >= 100 for meaningful statistics")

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