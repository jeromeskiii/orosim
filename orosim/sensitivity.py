import logging
import math
import numpy as np
from dataclasses import dataclass
from typing import Optional

from orosim.physics import OROPhysics, YARDS_PER_MILE
from orosim.tactical import OROTactical

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SensitivityResult:
    parameter: str
    baseline_value: float
    p05: float
    p50: float
    p95: float
    mean: float
    std_dev: float
    elasticity_pct: float

    def to_dict(self) -> dict:
        return {
            'parameter': self.parameter,
            'baseline_value': self.baseline_value,
            'p05': round(self.p05, 2),
            'p50': round(self.p50, 2),
            'p95': round(self.p95, 2),
            'mean': round(self.mean, 2),
            'std_dev': round(self.std_dev, 2),
            'elasticity_pct': round(self.elasticity_pct, 3),
        }


def _ci(arr, confidence=0.95):
    lo = (1 - confidence) / 2
    hi = 1 - lo
    return {
        'p50': float(np.median(arr)),
        'p05': float(np.percentile(arr, lo * 100)),
        'p95': float(np.percentile(arr, hi * 100)),
        'mean': float(np.mean(arr)),
        'std': float(np.std(arr)),
    }


class OROSensitivity:

    @staticmethod
    def one_at_a_time(
        base_troop_count: int,
        base_area_sq_mi: float,
        base_yield_kt: float = 40.0,
        base_v_class: str = 'B',
        base_terrain: str = 'open',
        base_n_bombs: int = 1,
        base_spacing_yd: float = 3000.0,
        base_wind_speed_mph: float = 15.0,
        n_simulations: int = 1000,
        seed: Optional[int] = None,
    ) -> list[SensitivityResult]:
        base_density = base_troop_count / base_area_sq_mi

        base_mc = OROPhysics.monte_carlo_casualties(
            base_troop_count, base_area_sq_mi, base_yield_kt,
            base_v_class, base_terrain, n_simulations, seed=seed,
        )
        base_dead_p50 = base_mc['dead']['p50']
        base_fallout = OROPhysics.calculate_fallout(base_yield_kt, base_wind_speed_mph, 3.0)
        base_dose_rate = base_fallout.dose_rate_rads_hr

        params = {
            'yield_kt': base_yield_kt,
            'troop_count': base_troop_count,
            'area_sq_mi': base_area_sq_mi,
            'spacing_yd': base_spacing_yd,
            'wind_speed_mph': base_wind_speed_mph,
        }

        results = []

        for param_name, base_val in params.items():
            samples = []
            for frac in (0.5, 0.75, 1.0, 1.25, 1.5):
                varied = base_val * frac
                if param_name == 'yield_kt':
                    mc = OROPhysics.monte_carlo_casualties(
                        base_troop_count, base_area_sq_mi, varied,
                        base_v_class, base_terrain, n_simulations, seed=seed,
                    )
                    samples.append(mc['dead']['p50'])
                elif param_name == 'troop_count':
                    density = varied / base_area_sq_mi
                    radii = OROPhysics.get_damage_radii(base_yield_kt, base_v_class, base_terrain)
                    a_severe = math.pi * ((radii['severe'] / YARDS_PER_MILE) ** 2)
                    killed = a_severe * density * 0.5
                    samples.append(int(np.clip(killed, 0, varied)))
                elif param_name == 'area_sq_mi':
                    density = base_troop_count / varied
                    radii = OROPhysics.get_damage_radii(base_yield_kt, base_v_class, base_terrain)
                    a_severe = math.pi * ((radii['severe'] / YARDS_PER_MILE) ** 2)
                    killed = a_severe * density * 0.5
                    samples.append(int(np.clip(killed, 0, base_troop_count)))
                elif param_name == 'spacing_yd':
                    est = OROPhysics.calculate_multibomb_casualties(
                        base_troop_count, base_area_sq_mi, base_n_bombs,
                        varied, base_yield_kt, base_v_class, base_terrain,
                    )
                    samples.append(est.dead)
                elif param_name == 'wind_speed_mph':
                    fallout = OROPhysics.calculate_fallout(base_yield_kt, varied, 3.0)
                    samples.append(fallout.dose_rate_rads_hr)

            if len(samples) >= 3:
                samples_arr = np.array(samples, dtype=float)
                ci_result = _ci(samples_arr)
                if param_name == 'wind_speed_mph':
                    elasticity = float((np.mean(samples_arr) - base_dose_rate) / base_dose_rate * 100) if base_dose_rate > 0 else 0.0
                else:
                    elasticity = float((np.mean(samples_arr) - base_dead_p50) / base_dead_p50 * 100) if base_dead_p50 > 0 else 0.0
                results.append(SensitivityResult(
                    parameter=param_name,
                    baseline_value=base_val,
                    p05=ci_result['p05'],
                    p50=ci_result['p50'],
                    p95=ci_result['p95'],
                    mean=ci_result['mean'],
                    std_dev=ci_result['std'],
                    elasticity_pct=elasticity,
                ))

        return results
