import logging
from typing import Optional

import numpy as np
from orosim.physics import OROPhysics, CasualtyEstimate
from orosim.exceptions import ValidationError, DeliveryProfileError

logger = logging.getLogger(__name__)

# Delivery profiles based on ORO-R-2 Para 31-32
# Intelligence lag and reliability vary by platform type
DELIVERY_PROFILES = {
    # 1950s platforms
    'medium_bomber': {'lag_h': 12, 'reliability': 0.85, 'label': 'B-29 Medium Bomber'},
    'tactical_fighter': {'lag_h': 3, 'reliability': 0.95, 'label': 'F-84 Tactical Fighter'},
    'guided_missile': {'lag_h': 0.5, 'reliability': 0.75, 'label': 'Guided Missile'},
    'light_bomber': {'lag_h': 8, 'reliability': 0.88, 'label': 'B-26 Light Bomber'},
    'heavy_bomber': {'lag_h': 18, 'reliability': 0.82, 'label': 'B-36 Heavy Bomber'},
    'attack_aircraft': {'lag_h': 2, 'reliability': 0.92, 'label': 'A-26 Attack Aircraft'},
    # Artillery (see ORO-R-2 Para 38 on atomic artillery)
    'atomic_cannon': {'lag_h': 1, 'reliability': 0.78, 'label': 'M65 Atomic Cannon'},
    'howitzer': {'lag_h': 0.75, 'reliability': 0.80, 'label': '280mm Howitzer'},
}

TERRAIN_MAP = {
    'open': 'open', 'urban': 'urban',
    'mountain': 'mountainous', 'mountainous': 'mountainous',
    'forest': 'forest', 'desert': 'desert',
}

_MARCH_KEYWORDS = ('march', 'jump-off', 'moving', 'column', 'advancing')


class OROTactical:

    @staticmethod
    def _resolve_v_class(desc: str) -> str:
        return 'A' if any(kw in desc.lower() for kw in _MARCH_KEYWORDS) else 'B'

    @staticmethod
    def _resolve_terrain(terrain: str) -> str:
        resolved = TERRAIN_MAP.get(terrain)
        if resolved is None:
            raise ValidationError('terrain', terrain, f"unknown terrain; valid: {list(TERRAIN_MAP.keys())}")
        return resolved

    @staticmethod
    def _get_delivery_profile(delivery_type: str) -> dict:
        profile = DELIVERY_PROFILES.get(delivery_type)
        if profile is None:
            raise DeliveryProfileError('delivery_type', delivery_type, f"unknown profile; valid: {list(DELIVERY_PROFILES.keys())}")
        return profile

    @staticmethod
    def plan_strike(target_description, troop_count, area_sq_mi, yield_kt=40, terrain='open'):
        if not target_description or not isinstance(target_description, str):
            raise ValidationError('target_description', target_description, "must be a non-empty string")
        if troop_count < 0:
            raise ValidationError('troop_count', troop_count, "must be >= 0")
        if area_sq_mi <= 0:
            raise ValidationError('area_sq_mi', area_sq_mi, "must be > 0")

        density = troop_count / area_sq_mi
        v_class = OROTactical._resolve_v_class(target_description)
        terrain_key = OROTactical._resolve_terrain(terrain)
        stats = OROPhysics.calculate_casualties(area_sq_mi, density, yield_kt, v_class, terrain_key)

        return {
            'target': target_description,
            'density': int(density),
            'vulnerability': v_class,
            'terrain': terrain_key,
            'per_warhead': stats,
        }

    @staticmethod
    def plan_multibomb_strike(
        target_description: str,
        troop_count: int,
        area_sq_mi: float,
        n_bombs: int = 1,
        spacing_yd: float = 3000,
        yield_kt: float = 40.0,
        terrain: str = 'open',
    ) -> dict:
        if not target_description or not isinstance(target_description, str):
            raise ValidationError('target_description', target_description, "must be a non-empty string")

        v_class = OROTactical._resolve_v_class(target_description)
        terrain_key = OROTactical._resolve_terrain(terrain)
        estimate = OROPhysics.calculate_multibomb_casualties(
            troop_count, area_sq_mi, n_bombs, spacing_yd, yield_kt, v_class, terrain_key,
        )
        density = troop_count / area_sq_mi

        logger.info("Strike plan: %s, %d troops, %d bombs, Class %s, %s",
                     target_description, troop_count, n_bombs, v_class, terrain_key)

        return {
            'target': target_description,
            'density': int(density),
            'vulnerability': v_class,
            'terrain': terrain_key,
            'n_bombs': n_bombs,
            'spacing_yd': int(spacing_yd),
            'estimate': estimate,
        }

    @staticmethod
    def calculate_presence_probability(lag_h, v_class):
        if lag_h < 0:
            raise ValidationError('lag_h', lag_h, "must be >= 0")
        if isinstance(v_class, str):
            decay_rate = 0.05 if v_class == 'A' else 0.02
        else:
            v_class_arr = np.array(v_class)
            decay_rate = np.where(v_class_arr == 'A', 0.05, 0.02)
        return np.exp(-decay_rate * lag_h)

    @staticmethod
    def simulate_campaign(target_list, delivery_type='medium_bomber'):
        profile = OROTactical._get_delivery_profile(delivery_type)
        results = []

        for t in target_list:
            plan = OROTactical.plan_strike(
                t['desc'], t['count'], t['area'],
                t.get('yield', 40), t.get('terrain', 'open'),
            )
            presence_prob = OROTactical.calculate_presence_probability(profile['lag_h'], plan['vulnerability'])

            plan['expected_total_dead'] = int(plan['per_warhead']['dead'] * presence_prob)
            plan['expected_total_injured'] = int(plan['per_warhead']['injured'] * presence_prob)
            plan['lag_h'] = profile['lag_h']
            plan['delivery'] = profile['label']
            plan['reliability'] = profile['reliability']
            plan['presence_probability'] = round(float(presence_prob), 2)
            results.append(plan)

        logger.info("Campaign simulated: %d targets via %s", len(target_list), profile['label'])
        return results

    @staticmethod
    def simulate_campaign_vectorized(target_list, delivery_type='medium_bomber'):
        profile = OROTactical._get_delivery_profile(delivery_type)

        counts = np.array([t['count'] for t in target_list])
        areas = np.array([t['area'] for t in target_list])
        yields = np.array([t.get('yield', 40.0) for t in target_list])
        v_classes = [OROTactical._resolve_v_class(t['desc']) for t in target_list]

        densities = counts / areas
        stats = OROPhysics.calculate_casualties(areas, densities, yields, v_classes)
        presence_probs = OROTactical.calculate_presence_probability(profile['lag_h'], v_classes)

        total_dead = (stats['dead'] * presence_probs).astype(int)
        total_injured = (stats['injured'] * presence_probs).astype(int)

        results = []
        for i, t in enumerate(target_list):
            results.append({
                'target': t['desc'],
                'expected_total_dead': int(total_dead[i]),
                'expected_total_injured': int(total_injured[i]),
                'presence_probability': round(float(presence_probs[i]), 2),
            })
        return results

    @staticmethod
    def compare_scenarios(scenarios: list[dict]) -> list[dict]:
        results = []
        for s in scenarios:
            multibomb = OROTactical.plan_multibomb_strike(
                s['target_description'],
                s['troop_count'],
                s['area_sq_mi'],
                s.get('n_bombs', 1),
                s.get('spacing_yd', 3000),
                s.get('yield_kt', 40.0),
                s.get('terrain', 'open'),
            )
            profile = OROTactical._get_delivery_profile(s.get('delivery_type', 'tactical_fighter'))
            presence_prob = OROTactical.calculate_presence_probability(
                profile['lag_h'], multibomb['vulnerability']
            )
            mc = OROPhysics.monte_carlo_casualties(
                s['troop_count'],
                s['area_sq_mi'],
                s.get('yield_kt', 40.0),
                multibomb['vulnerability'],
                multibomb['terrain'],
                s.get('mc_simulations', 10000),
                seed=s.get('seed', 42),
            )
            fallout = OROPhysics.calculate_fallout(
                s.get('yield_kt', 40.0),
                s.get('wind_speed_mph', 15.0),
                profile['lag_h'],
                wind_direction_deg=s.get('wind_direction_deg', 270.0),
            )
            est = multibomb['estimate']
            results.append({
                'scenario_id': s.get('scenario_id', len(results)),
                'target': s['target_description'],
                'troop_count': s['troop_count'],
                'area_sq_mi': s['area_sq_mi'],
                'n_bombs': s.get('n_bombs', 1),
                'yield_kt': s.get('yield_kt', 40.0),
                'delivery': profile['label'],
                'presence_probability': round(float(presence_prob), 3),
                'point_estimate': est.to_dict(),
                'monte_carlo': mc,
                'fallout': fallout.to_dict(),
            })
        return results

    @staticmethod
    def simulate_full(
        target_description: str,
        troop_count: int,
        area_sq_mi: float,
        n_bombs: int = 1,
        spacing_yd: float = 3000,
        yield_kt: float = 40.0,
        delivery_type: str = 'tactical_fighter',
        terrain: str = 'open',
        wind_speed_mph: float = 15.0,
        wind_direction_deg: float = 270.0,
        mc_simulations: int = 10000,
        seed: Optional[int] = None,
    ) -> dict:
        profile = OROTactical._get_delivery_profile(delivery_type)

        multibomb = OROTactical.plan_multibomb_strike(
            target_description, troop_count, area_sq_mi,
            n_bombs, spacing_yd, yield_kt, terrain,
        )
        presence_prob = OROTactical.calculate_presence_probability(profile['lag_h'], multibomb['vulnerability'])

        mc = OROPhysics.monte_carlo_casualties(
            troop_count, area_sq_mi, yield_kt, multibomb['vulnerability'],
            multibomb['terrain'], mc_simulations, seed=seed,
        )

        # time_hours uses delivery lag as a proxy for H+N fallout decay time
        # (time elapsed between detonation and assessment)
        fallout = OROPhysics.calculate_fallout(
            yield_kt, wind_speed_mph, time_hours=profile['lag_h'],
            wind_direction_deg=wind_direction_deg,
        )
        blast = OROPhysics.calculate_blast_overpressure(yield_kt, 5.0)
        thermal = OROPhysics.calculate_thermal_radiation(yield_kt, 2.3)
        crater = OROPhysics.calculate_crater(yield_kt)

        est = multibomb['estimate']

        logger.info("Full simulation complete: %s, %d dead (point), MC median=%d",
                     target_description, est.dead, mc['dead']['p50'])

        return {
            'target': target_description,
            'troop_count': troop_count,
            'area_sq_mi': area_sq_mi,
            'density': multibomb['density'],
            'vulnerability': multibomb['vulnerability'],
            'terrain': multibomb['terrain'],
            'delivery': profile['label'],
            'lag_hours': profile['lag_h'],
            'reliability': profile['reliability'],
            'presence_probability': round(float(presence_prob), 3),
            'strike_package': f"{n_bombs}x {yield_kt:.0f}-KT",
            'spacing_yd': int(spacing_yd),
            'point_estimate': est.to_dict(),
            'monte_carlo': mc,
            'fallout': fallout.to_dict(),
            'blast_overpressure': blast.to_dict(),
            'thermal_radiation': thermal.to_dict(),
            'crater': crater.to_dict(),
        }
