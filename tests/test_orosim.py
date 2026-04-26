import unittest
import numpy as np
import os
import tempfile

from orosim.physics import (
    OROPhysics, YARDS_PER_MILE, NOMINAL_YIELD_KT,
    DamageZones, CasualtyEstimate, FalloutPlume,
    BlastOverpressure, ThermalRadiation, CraterMetrics,
    VALID_TERRAINS, VALID_VULNERABILITY_CLASSES,
)
from orosim.tactical import OROTactical
from orosim.sensitivity import OROSensitivity, SensitivityResult
from orosim.exceptions import ValidationError, DeliveryProfileError


class TestInputValidation(unittest.TestCase):
    def test_negative_troop_count(self):
        with self.assertRaises(ValidationError):
            OROPhysics.calculate_multibomb_casualties(-100, 10.0, 1)

    def test_zero_area(self):
        with self.assertRaises(ValidationError):
            OROPhysics.calculate_casualties(0.0, 1000, 40.0, 'B')

    def test_negative_area(self):
        with self.assertRaises(ValidationError):
            OROPhysics.calculate_casualties(-5.0, 1000, 40.0, 'B')

    def test_zero_yield(self):
        with self.assertRaises(ValidationError):
            OROPhysics.get_scaling_factor(0.0)

    def test_negative_yield(self):
        with self.assertRaises(ValidationError):
            OROPhysics.get_scaling_factor(-10.0)

    def test_invalid_vulnerability_class(self):
        with self.assertRaises(ValidationError):
            OROPhysics.get_damage_radii(40.0, 'Z')

    def test_invalid_terrain(self):
        with self.assertRaises(ValidationError):
            OROPhysics.get_damage_radii(40.0, 'B', 'swamp')

    def test_invalid_delivery_profile(self):
        with self.assertRaises(DeliveryProfileError):
            OROTactical._get_delivery_profile('stealth_bomber')

    def test_empty_target_description(self):
        with self.assertRaises(ValidationError):
            OROTactical.plan_strike('', 10000, 10.0)

    def test_negative_lag(self):
        with self.assertRaises(ValidationError):
            OROTactical.calculate_presence_probability(-1, 'A')

    def test_too_few_mc_simulations(self):
        with self.assertRaises(ValidationError):
            OROPhysics.monte_carlo_casualties(10000, 10.0, 40.0, n_simulations=10)

    def test_negative_bombs(self):
        with self.assertRaises(ValidationError):
            OROPhysics.calculate_multibomb_casualties(10000, 10.0, -1)


class TestOROPhysicsScaling(unittest.TestCase):
    def test_nominal_yield_scaling_is_one(self):
        factor = OROPhysics.get_scaling_factor(40.0)
        self.assertAlmostEqual(float(factor), 1.0, places=10)

    def test_double_yield_scaling(self):
        factor = OROPhysics.get_scaling_factor(80.0)
        self.assertAlmostEqual(float(factor), 2.0 ** (1 / 3), places=8)

    def test_vectorized_scaling(self):
        factors = OROPhysics.get_scaling_factor(np.array([40.0, 80.0, 160.0]))
        self.assertEqual(len(factors), 3)
        self.assertAlmostEqual(float(factors[0]), 1.0, places=8)


class TestDamageRadii(unittest.TestCase):
    def test_class_b_baselines(self):
        radii = OROPhysics.get_damage_radii(40.0, 'B')
        self.assertAlmostEqual(float(radii['severe']), 1750, places=0)
        self.assertAlmostEqual(float(radii['moderate']), 2550, places=0)
        self.assertAlmostEqual(float(radii['light']), 3850, places=0)

    def test_class_ordering(self):
        r_a = OROPhysics.get_damage_radii(40.0, 'A')
        r_b = OROPhysics.get_damage_radii(40.0, 'B')
        r_c = OROPhysics.get_damage_radii(40.0, 'C')
        self.assertGreater(float(r_a['severe']), float(r_b['severe']))
        self.assertGreater(float(r_b['severe']), float(r_c['severe']))

    def test_higher_yield_larger_radii(self):
        r80 = OROPhysics.get_damage_radii(80.0, 'B')
        r40 = OROPhysics.get_damage_radii(40.0, 'B')
        self.assertGreater(float(r80['severe']), float(r40['severe']))

    def test_terrain_effects(self):
        r_urban = OROPhysics.get_damage_radii(40.0, 'B', 'urban')
        r_open = OROPhysics.get_damage_radii(40.0, 'B', 'open')
        self.assertLess(float(r_urban['severe']), float(r_open['severe']))

    def test_all_terrains_valid(self):
        for t in VALID_TERRAINS:
            radii = OROPhysics.get_damage_radii(40.0, 'B', t)
            self.assertGreater(float(radii['severe']), 0)

    def test_all_vulnerability_classes(self):
        for vc in VALID_VULNERABILITY_CLASSES:
            radii = OROPhysics.get_damage_radii(40.0, vc)
            self.assertGreater(float(radii['severe']), 0)


class TestCasualtyCalculation(unittest.TestCase):
    def test_scalar_casualties(self):
        result = OROPhysics.calculate_casualties(10.0, 1000, 40.0, 'B')
        self.assertGreater(result['dead'], 0)
        self.assertGreater(result['injured'], 0)

    def test_casualties_scale_with_density(self):
        low = OROPhysics.calculate_casualties(10.0, 500, 40.0, 'B')
        high = OROPhysics.calculate_casualties(10.0, 2000, 40.0, 'B')
        self.assertGreater(high['dead'], low['dead'])

    def test_zero_density_zero_casualties(self):
        result = OROPhysics.calculate_casualties(10.0, 0, 40.0, 'B')
        self.assertEqual(result['dead'], 0)
        self.assertEqual(result['injured'], 0)

    def test_vectorized_casualties(self):
        areas = np.array([10.0, 20.0])
        densities = np.array([1000, 500])
        yields = np.array([40.0, 40.0])
        result = OROPhysics.calculate_casualties(areas, densities, yields, ['B', 'B'])
        self.assertEqual(len(result['dead']), 2)


class TestMultibombOverlap(unittest.TestCase):
    def test_single_bomb_matches_basic(self):
        result = OROPhysics.calculate_multibomb_casualties(50000, 10.0, 1, 3000, 40.0, 'B')
        basic = OROPhysics.calculate_casualties(10.0, 5000, 40.0, 'B')
        self.assertEqual(result.dead, basic['dead'])

    def test_two_bombs_more_than_one(self):
        one = OROPhysics.calculate_multibomb_casualties(100000, 20.0, 1, 6000, 40.0, 'B')
        two = OROPhysics.calculate_multibomb_casualties(100000, 20.0, 2, 6000, 40.0, 'B')
        self.assertGreater(two.dead, one.dead)

    def test_two_bombs_less_than_double(self):
        one = OROPhysics.calculate_multibomb_casualties(50000, 10.0, 1, 3000, 40.0, 'B')
        two = OROPhysics.calculate_multibomb_casualties(50000, 10.0, 2, 3000, 40.0, 'B')
        self.assertLess(two.dead, one.dead * 2)

    def test_zero_bombs(self):
        result = OROPhysics.calculate_multibomb_casualties(50000, 10.0, 0, 3000, 40.0, 'B')
        self.assertEqual(result.dead, 0)
        self.assertEqual(result.injured, 0)

    def test_casualties_cannot_exceed_troop_count(self):
        result = OROPhysics.calculate_multibomb_casualties(100, 0.1, 10, 500, 40.0, 'A')
        self.assertLessEqual(result.total, 100)

    def test_returns_dataclass(self):
        result = OROPhysics.calculate_multibomb_casualties(50000, 10.0, 1, 3000, 40.0, 'B')
        self.assertIsInstance(result, CasualtyEstimate)
        self.assertIsInstance(result.to_dict(), dict)

    def test_n_bombs_one_spacing_does_not_affect(self):
        r1 = OROPhysics.calculate_multibomb_casualties(50000, 10.0, 1, 1000, 40.0, 'B')
        r2 = OROPhysics.calculate_multibomb_casualties(50000, 10.0, 1, 5000, 40.0, 'B')
        self.assertEqual(r1.dead, r2.dead)


class TestFallout(unittest.TestCase):
    def test_basic_fallout(self):
        fo = OROPhysics.calculate_fallout(40.0, 15.0, 1.0)
        self.assertIsInstance(fo, FalloutPlume)
        self.assertGreater(fo.downwind_mi, 0)
        self.assertGreater(fo.dose_rate_rads_hr, 0)

    def test_longer_time_lower_dose(self):
        fo_1h = OROPhysics.calculate_fallout(40.0, 15.0, 1.0)
        fo_6h = OROPhysics.calculate_fallout(40.0, 15.0, 6.0)
        self.assertLess(fo_6h.dose_rate_rads_hr, fo_1h.dose_rate_rads_hr)

    def test_higher_yield_more_fallout(self):
        fo40 = OROPhysics.calculate_fallout(40.0, 15.0, 1.0)
        fo80 = OROPhysics.calculate_fallout(80.0, 15.0, 1.0)
        self.assertGreater(fo80.dose_rate_rads_hr, fo40.dose_rate_rads_hr)

    def test_zero_wind_short_distance(self):
        fo = OROPhysics.calculate_fallout(40.0, 0.0, 1.0)
        self.assertGreaterEqual(fo.downwind_mi, 0)


class TestBlastOverpressure(unittest.TestCase):
    def test_blast_returns_dataclass(self):
        blast = OROPhysics.calculate_blast_overpressure(40.0, 5.0)
        self.assertIsInstance(blast, BlastOverpressure)
        self.assertIsInstance(blast.to_dict(), dict)

    def test_blast_radius_positive(self):
        blast = OROPhysics.calculate_blast_overpressure(40.0, 5.0)
        self.assertGreater(blast.radius_yd, 0)

    def test_blast_reflected_greater_than_incident(self):
        blast = OROPhysics.calculate_blast_overpressure(40.0, 5.0)
        self.assertGreater(blast.reflected_pressure_psi, blast.overpressure_psi)

    def test_higher_yield_larger_radius(self):
        b40 = OROPhysics.calculate_blast_overpressure(40.0, 5.0)
        b80 = OROPhysics.calculate_blast_overpressure(80.0, 5.0)
        self.assertGreater(b80.radius_yd, b40.radius_yd)


class TestThermalRadiation(unittest.TestCase):
    def test_thermal_returns_dataclass(self):
        therm = OROPhysics.calculate_thermal_radiation(40.0, 2.3)
        self.assertIsInstance(therm, ThermalRadiation)
        self.assertIsInstance(therm.to_dict(), dict)

    def test_thermal_radius_positive(self):
        therm = OROPhysics.calculate_thermal_radiation(40.0, 2.3)
        self.assertGreater(therm.radius_yd, 0)

    def test_thermal_severity_classes(self):
        t1 = OROPhysics.calculate_thermal_radiation(40.0, 1.0)
        t2 = OROPhysics.calculate_thermal_radiation(40.0, 3.0)
        t3 = OROPhysics.calculate_thermal_radiation(40.0, 6.0)
        self.assertEqual(t1.severity, 'first-degree')
        self.assertEqual(t2.severity, 'second-degree')
        self.assertEqual(t3.severity, 'third-degree')


class TestCrater(unittest.TestCase):
    def test_crater_returns_dataclass(self):
        crater = OROPhysics.calculate_crater(40.0)
        self.assertIsInstance(crater, CraterMetrics)
        self.assertIsInstance(crater.to_dict(), dict)

    def test_crater_dimensions_positive(self):
        crater = OROPhysics.calculate_crater(40.0)
        self.assertGreater(crater.crater_diameter_ft, 0)
        self.assertGreater(crater.crater_depth_ft, 0)
        self.assertGreater(crater.lip_height_ft, 0)

    def test_crater_diameter_larger_than_depth(self):
        crater = OROPhysics.calculate_crater(40.0)
        self.assertGreater(crater.crater_diameter_ft, crater.crater_depth_ft)


class TestCumulativeDose(unittest.TestCase):
    def test_cumulative_dose_basic(self):
        dose = OROPhysics.calculate_cumulative_radiation_dose(40.0, 15.0, 3.0, 2.0)
        self.assertIn('integrated_dose_rads', dose)
        self.assertGreater(dose['integrated_dose_rads'], 0)

    def test_cumulative_dose_distance_falloff(self):
        close = OROPhysics.calculate_cumulative_radiation_dose(40.0, 15.0, 3.0, 1.0)
        far = OROPhysics.calculate_cumulative_radiation_dose(40.0, 15.0, 3.0, 5.0)
        self.assertGreater(close['integrated_dose_rads'], far['integrated_dose_rads'])


class TestMonteCarlo(unittest.TestCase):
    def test_basic_mc(self):
        mc = OROPhysics.monte_carlo_casualties(50000, 10.0, 40.0, 'B', 'open', 1000, seed=42)
        self.assertEqual(mc['n_simulations'], 1000)
        self.assertGreater(mc['dead']['p50'], 0)

    def test_ci_ordering(self):
        mc = OROPhysics.monte_carlo_casualties(50000, 10.0, 40.0, 'B', 'open', 5000, seed=42)
        for key in ('dead', 'injured', 'total_casualties'):
            s = mc[key]
            self.assertLessEqual(s['p05'], s['p50'])
            self.assertLessEqual(s['p50'], s['p95'])

    def test_deterministic_with_seed(self):
        mc1 = OROPhysics.monte_carlo_casualties(50000, 10.0, 40.0, 'B', 'open', 1000, seed=123)
        mc2 = OROPhysics.monte_carlo_casualties(50000, 10.0, 40.0, 'B', 'open', 1000, seed=123)
        self.assertEqual(mc1['dead']['p50'], mc2['dead']['p50'])


class TestOROTactical(unittest.TestCase):
    def test_plan_strike(self):
        plan = OROTactical.plan_strike('CCF reserve at Taechon', 22000, 10.0)
        self.assertEqual(plan['vulnerability'], 'B')
        self.assertEqual(plan['density'], 2200)

    def test_plan_strike_march_class_a(self):
        plan = OROTactical.plan_strike('CCF march column', 10000, 50.0)
        self.assertEqual(plan['vulnerability'], 'A')

    def test_presence_probability_decay(self):
        p_short = OROTactical.calculate_presence_probability(1.0, 'A')
        p_long = OROTactical.calculate_presence_probability(12.0, 'A')
        self.assertGreater(p_short, p_long)

    def test_class_a_decays_faster(self):
        p_a = OROTactical.calculate_presence_probability(6.0, 'A')
        p_b = OROTactical.calculate_presence_probability(6.0, 'B')
        self.assertGreater(p_b, p_a)

    def test_scalar_vectorized_parity(self):
        targets = [{'desc': 'CCF static force', 'count': 10000, 'area': 20.0}]
        scalar = OROTactical.simulate_campaign(targets, 'tactical_fighter')
        vector = OROTactical.simulate_campaign_vectorized(targets, 'tactical_fighter')
        self.assertEqual(scalar[0]['expected_total_dead'], vector[0]['expected_total_dead'])

    def test_simulate_full(self):
        result = OROTactical.simulate_full(
            'CCF reserve at Taechon', 22000, 10.0,
            n_bombs=1, yield_kt=40.0, mc_simulations=500,
        )
        self.assertIn('point_estimate', result)
        self.assertIn('monte_carlo', result)
        self.assertIn('fallout', result)
        self.assertIn('blast_overpressure', result)
        self.assertIn('thermal_radiation', result)
        self.assertIn('crater', result)
        self.assertIsInstance(result['point_estimate'], dict)

    def test_simulate_full_uses_parameters(self):
        result = OROTactical.simulate_full(
            'CCF march column', 22000, 10.0,
            n_bombs=3, spacing_yd=2000.0, yield_kt=80.0,
            delivery_type='medium_bomber', terrain='urban',
            wind_speed_mph=20.0, wind_direction_deg=90.0,
            mc_simulations=500,
        )
        self.assertEqual(result['strike_package'], '3x 80-KT')
        self.assertEqual(result['spacing_yd'], 2000)
        self.assertEqual(result['vulnerability'], 'A')
        self.assertEqual(result['terrain'], 'urban')
        self.assertEqual(result['delivery'], 'B-29 Medium Bomber')

    def test_multibomb_strike(self):
        result = OROTactical.plan_multibomb_strike(
            'Line Baker defense', 120000, 200.0,
            n_bombs=6, terrain='mountain',
        )
        self.assertEqual(result['n_bombs'], 6)
        self.assertEqual(result['terrain'], 'mountainous')

    def test_terrain_normalization_mountain(self):
        r_mountain = OROPhysics.get_damage_radii(40.0, 'B', 'mountainous')
        self.assertGreater(float(r_mountain['severe']), 0)

    def test_compare_scenarios(self):
        scenarios = [
            {
                'scenario_id': 0,
                'target_description': 'CCF static reserve',
                'troop_count': 22000,
                'area_sq_mi': 10.0,
                'n_bombs': 1,
                'yield_kt': 40.0,
                'delivery_type': 'tactical_fighter',
                'terrain': 'open',
                'mc_simulations': 500,
                'seed': 42,
            },
            {
                'scenario_id': 1,
                'target_description': 'CCF march column',
                'troop_count': 22000,
                'area_sq_mi': 10.0,
                'n_bombs': 2,
                'yield_kt': 40.0,
                'delivery_type': 'tactical_fighter',
                'terrain': 'open',
                'mc_simulations': 500,
                'seed': 42,
            },
        ]
        results = OROTactical.compare_scenarios(scenarios)
        self.assertEqual(len(results), 2)
        self.assertIn('point_estimate', results[0])
        self.assertIn('monte_carlo', results[0])


class TestSensitivity(unittest.TestCase):
    def test_sensitivity_returns_list(self):
        results = OROSensitivity.one_at_a_time(
            base_troop_count=22000,
            base_area_sq_mi=10.0,
            base_yield_kt=40.0,
            n_simulations=500,
            seed=42,
        )
        self.assertIsInstance(results, list)
        for r in results:
            self.assertIsInstance(r, SensitivityResult)

    def test_sensitivity_has_yield_and_troop(self):
        results = OROSensitivity.one_at_a_time(
            base_troop_count=22000, base_area_sq_mi=10.0, n_simulations=500, seed=42,
        )
        param_names = {r.parameter for r in results}
        self.assertIn('yield_kt', param_names)

    def test_sensitivity_to_dict(self):
        results = OROSensitivity.one_at_a_time(
            base_troop_count=22000, base_area_sq_mi=10.0, n_simulations=500, seed=42,
        )
        for r in results:
            d = r.to_dict()
            self.assertIn('parameter', d)
            self.assertIn('p50', d)
            self.assertIn('elasticity_pct', d)


class TestDataclassSerialization(unittest.TestCase):
    def test_casualty_estimate_to_dict(self):
        est = CasualtyEstimate(dead=100, injured=200, area_sq_mi=5.0)
        d = est.to_dict()
        self.assertEqual(d['dead'], 100)
        self.assertEqual(d['injured'], 200)
        self.assertEqual(est.total, 300)

    def test_fallout_plume_to_dict(self):
        plume = FalloutPlume(downwind_mi=10.0, max_width_mi=3.0, area_sq_mi=20.0, dose_rate_rads_hr=500.0)
        d = plume.to_dict()
        self.assertIn('downwind_mi', d)
        self.assertIn('dose_rate_rads_hr', d)

    def test_damage_zones_to_dict(self):
        zones = DamageZones(severe_yd=1750, moderate_yd=2550, light_yd=3850)
        d = zones.to_dict()
        self.assertEqual(d['severe_yd'], 1750)

    def test_frozen_dataclass(self):
        est = CasualtyEstimate(dead=100, injured=200, area_sq_mi=5.0)
        with self.assertRaises(AttributeError):
            est.dead = 50

    def test_blast_overpressure_to_dict(self):
        blast = BlastOverpressure(overpressure_psi=5.0, radius_yd=1000.0, reflected_pressure_psi=10.0)
        d = blast.to_dict()
        self.assertIn('overpressure_psi', d)
        self.assertIn('radius_yd', d)

    def test_thermal_radiation_to_dict(self):
        therm = ThermalRadiation(flux_kcal_cm2_hr=2.3, radius_yd=5000.0, severity='first-degree')
        d = therm.to_dict()
        self.assertIn('severity', d)
        self.assertIn('radius_yd', d)

    def test_crater_metrics_to_dict(self):
        crater = CraterMetrics(crater_diameter_ft=220.0, crater_depth_ft=55.0, lip_height_ft=22.0)
        d = crater.to_dict()
        self.assertIn('crater_diameter_ft', d)


class TestAnalyzer(unittest.TestCase):
    def setUp(self):
        import pandas as pd
        self.csv_path = tempfile.mktemp(suffix='.csv')
        data = {
            'n_targets': [50000],
            'scalar_time': [0.2],
            'vector_time': [0.04],
            'speedup': [5.0],
            'timestamp': [1234567890.0],
        }
        pd.DataFrame(data).to_csv(self.csv_path, index=False)

    def tearDown(self):
        if os.path.exists(self.csv_path):
            os.remove(self.csv_path)

    def test_analyze(self):
        from orosim.analysis import OrosimPerformanceAnalyzer
        analyzer = OrosimPerformanceAnalyzer(csv_path=self.csv_path)
        summary, err = analyzer.analyze()
        self.assertIsNone(err)
        self.assertEqual(summary['speedup'], 5.0)

    def test_missing_file(self):
        from orosim.analysis import OrosimPerformanceAnalyzer
        analyzer = OrosimPerformanceAnalyzer(csv_path='/nonexistent.csv')
        summary, err = analyzer.analyze()
        self.assertIsNone(summary)
        self.assertEqual(err, "File not found")


class TestVizSmoke(unittest.TestCase):
    def test_plot_damage_zones(self):
        from orosim.viz import plot_damage_zones
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
            path = f.name
        try:
            result = plot_damage_zones(40.0, 'B', 'open', 2, 3000, path)
            self.assertTrue(os.path.exists(path))
            self.assertGreater(os.path.getsize(path), 1000)
        finally:
            os.unlink(path)

    def test_plot_fallout_plume(self):
        from orosim.viz import plot_fallout_plume
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
            path = f.name
        try:
            result = plot_fallout_plume(40.0, 15.0, 3.0, path)
            self.assertTrue(os.path.exists(path))
            self.assertGreater(os.path.getsize(path), 1000)
        finally:
            os.unlink(path)

    def test_plot_blast_overpressure(self):
        from orosim.viz import plot_blast_overpressure
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
            path = f.name
        try:
            result = plot_blast_overpressure(40.0, path)
            self.assertTrue(os.path.exists(path))
            self.assertGreater(os.path.getsize(path), 500)
        finally:
            os.unlink(path)

    def test_plot_thermal_radiation(self):
        from orosim.viz import plot_thermal_radiation
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
            path = f.name
        try:
            result = plot_thermal_radiation(40.0, path)
            self.assertTrue(os.path.exists(path))
            self.assertGreater(os.path.getsize(path), 500)
        finally:
            os.unlink(path)

    def test_plot_sensitivity_tornado(self):
        from orosim.viz import plot_sensitivity_tornado
        results = OROSensitivity.one_at_a_time(
            base_troop_count=22000, base_area_sq_mi=10.0, n_simulations=200, seed=42,
        )
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
            path = f.name
        try:
            result = plot_sensitivity_tornado(results, path)
            self.assertTrue(os.path.exists(path))
        finally:
            os.unlink(path)

    def test_plot_scenario_comparison(self):
        from orosim.viz import plot_scenario_comparison
        scenarios = [
            {
                'scenario_id': 0,
                'target': 'Target A',
                'monte_carlo': {
                    'dead': {'p50': 1000, 'p05': 800, 'p95': 1200},
                    'injured': {'p50': 500, 'p05': 400, 'p95': 600},
                    'total_casualties': {'p50': 1500, 'p05': 1200, 'p95': 1800},
                },
            },
            {
                'scenario_id': 1,
                'target': 'Target B',
                'monte_carlo': {
                    'dead': {'p50': 2000, 'p05': 1600, 'p95': 2400},
                    'injured': {'p50': 1000, 'p05': 800, 'p95': 1200},
                    'total_casualties': {'p50': 3000, 'p05': 2400, 'p95': 3600},
                },
            },
        ]
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
            path = f.name
        try:
            result = plot_scenario_comparison(scenarios, path)
            self.assertTrue(os.path.exists(path))
        finally:
            os.unlink(path)


if __name__ == '__main__':
    unittest.main()