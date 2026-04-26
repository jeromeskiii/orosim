#!/usr/bin/env python3
import argparse
import json
import logging
import sys
from pathlib import Path

from orosim.exceptions import OROSIMError, ValidationError


def cmd_bench(args):
    from orosim.benchmark import run_benchmark
    run_benchmark(args.n)


def cmd_simulate(args):
    from orosim.tactical import OROTactical

    result = OROTactical.simulate_full(
        target_description=args.target,
        troop_count=args.troops,
        area_sq_mi=args.area,
        n_bombs=args.bombs,
        spacing_yd=args.spacing,
        yield_kt=args.yield_kt,
        delivery_type=args.delivery,
        terrain=args.terrain,
        wind_speed_mph=args.wind,
        wind_direction_deg=args.wind_dir,
        mc_simulations=args.mc_sims,
    )

    est = result['point_estimate']
    mc = result['monte_carlo']
    fo = result['fallout']
    blast = result['blast_overpressure']
    therm = result['thermal_radiation']
    crater = result['crater']

    print(f"\n{'=' * 60}")
    print(f"  ORO-R-2 Tactical Nuclear Strike Assessment")
    print(f"{'=' * 60}")
    print(f"  Target:           {result['target']}")
    print(f"  Troop Count:      {result['troop_count']:,}")
    print(f"  Area:             {result['area_sq_mi']} sq mi")
    print(f"  Density:          {result['density']:,} men/sq mi")
    print(f"  Vulnerability:   Class {result['vulnerability']}")
    print(f"  Terrain:          {result['terrain']}")
    print(f"  Delivery:         {result['delivery']}")
    print(f"  Intel Lag:        {result['lag_hours']}h")
    print(f"  Reliability:      {result['reliability']:.0%}")
    print(f"  Presence Prob:    {result['presence_probability']:.1%}")
    print(f"  Strike Package:   {result['strike_package']}")
    print(f"  Spacing:          {result['spacing_yd']} yd")
    print(f"\n  {'─' * 56}")
    print(f"  POINT ESTIMATE (with overlap correction)")
    print(f"  {'─' * 56}")
    print(f"  Dead:             {est['dead']:,}")
    print(f"  Injured:          {est['injured']:,}")
    print(f"  Total:            {est['dead'] + est['injured']:,}")
    print(f"  Area Affected:    {est['area_sq_mi']} sq mi")
    print(f"\n  {'─' * 56}")
    print(f"  MONTE CARLO UNCERTAINTY ({mc['n_simulations']:,} runs)")
    print(f"  {'─' * 56}")
    for key in ('dead', 'injured', 'total_casualties'):
        s = mc[key]
        label = key.replace('_', ' ').title()
        print(f"  {label:20s}  Median: {s['p50']:>8,}  90% CI: [{s['p05']:>8,} — {s['p95']:>8,}]")
    print(f"\n  {'─' * 56}")
    print(f"  FALLOUT (H+{result['lag_hours']}h, wind {args.wind} mph @ {args.wind_dir}°)")
    print(f"  {'─' * 56}")
    print(f"  Downwind:         {fo['downwind_mi']} mi")
    print(f"  Max Width:        {fo['max_width_mi']} mi")
    print(f"  Area:             {fo['area_sq_mi']} sq mi")
    print(f"  Dose Rate:        {fo['dose_rate_rads_hr']} rads/hr")
    print(f"\n  {'─' * 56}")
    print(f"  BLAST OVERPRESSURE (5 psi reference)")
    print(f"  {'─' * 56}")
    print(f"  Radius:           {blast['radius_yd']:,.0f} yd ({blast['radius_yd']/1760:.2f} mi)")
    print(f"  Overpressure:     {blast['overpressure_psi']} psi")
    print(f"  Reflected:        {blast['reflected_pressure_psi']} psi")
    print(f"\n  {'─' * 56}")
    print(f"  THERMAL RADIATION")
    print(f"  {'─' * 56}")
    print(f"  Radius:           {therm['radius_yd']:,.0f} yd ({therm['radius_yd']/1760:.2f} mi)")
    print(f"  Flux:             {therm['flux_kcal_cm2_hr']} kcal/cm2/hr")
    print(f"  Severity:          {therm['severity']}")
    print(f"\n  {'─' * 56}")
    print(f"  CRATER")
    print(f"  {'─' * 56}")
    print(f"  Diameter:          {crater['crater_diameter_ft']:,.0f} ft")
    print(f"  Depth:            {crater['crater_depth_ft']:,.0f} ft")
    print(f"  Lip Height:       {crater['lip_height_ft']:,.0f} ft")
    print(f"{'=' * 60}")

    if args.json:
        with open(args.json, 'w') as f:
            json.dump(result, f, indent=2, default=str)
        print(f"\n  Results saved to {args.json}")

    if args.plot:
        from orosim.viz import plot_damage_zones, plot_fallout_plume
        from orosim.viz import plot_blast_overpressure, plot_thermal_radiation
        plot_damage_zones(args.yield_kt, result['vulnerability'], result['terrain'], args.bombs, args.spacing, 'damage_zones.png')
        plot_fallout_plume(args.yield_kt, args.wind, result['lag_hours'], 'fallout_plume.png')
        plot_blast_overpressure(args.yield_kt, 'blast_overpressure.png')
        plot_thermal_radiation(args.yield_kt, 'thermal_radiation.png')
        print(f"  Plots saved: damage_zones.png, fallout_plume.png, blast_overpressure.png, thermal_radiation.png")


def cmd_compare(args):
    from orosim.tactical import OROTactical

    scenarios = []
    for i, target_desc in enumerate(args.targets):
        scenarios.append({
            'scenario_id': i,
            'target_description': target_desc,
            'troop_count': args.troops[i] if i < len(args.troops) else args.troops[-1],
            'area_sq_mi': args.areas[i] if i < len(args.areas) else args.areas[-1],
            'n_bombs': args.bombs[i] if i < len(args.bombs) else args.bombs[-1],
            'yield_kt': args.yields[i] if i < len(args.yields) else args.yields[-1],
            'delivery_type': args.delivery,
            'terrain': args.terrain,
            'wind_speed_mph': args.wind,
            'mc_simulations': args.mc_sims,
            'seed': args.seed,
        })

    results = OROTactical.compare_scenarios(scenarios)

    print(f"\n{'=' * 70}")
    print(f"  Scenario Comparison — {len(results)} scenarios")
    print(f"{'=' * 70}")
    for r in results:
        print(f"\n  Scenario {r['scenario_id']}: {r['target']}")
        print(f"  Troops: {r['troop_count']:,}  Area: {r['area_sq_mi']} sq mi  "
              f"Bombs: {r['n_bombs']}x {r['yield_kt']:.0f} KT")
        print(f"  Delivery: {r['delivery']}  Presence: {r['presence_probability']:.1%}")
        est = r['point_estimate']
        mc = r['monte_carlo']
        print(f"  Point Estimate:  Dead: {est['dead']:,}  Injured: {est['injured']:,}")
        print(f"  Monte Carlo:     Median Dead: {mc['dead']['p50']:,}  "
              f"90% CI: [{mc['dead']['p05']:,} — {mc['dead']['p95']:,}]")

    if args.plot:
        from orosim.viz import plot_scenario_comparison
        plot_scenario_comparison(results, 'scenario_comparison.png')
        print(f"\n  Plot saved: scenario_comparison.png")

    if args.json:
        with open(args.json, 'w') as f:
            json.dump(results, f, indent=2, default=str)
        print(f"\n  Results saved to {args.json}")


def cmd_sensitivity(args):
    from orosim.sensitivity import OROSensitivity

    results = OROSensitivity.one_at_a_time(
        base_troop_count=args.troops,
        base_area_sq_mi=args.area,
        base_yield_kt=args.yield_kt,
        base_v_class=args.vclass,
        base_terrain=args.terrain,
        base_n_bombs=args.bombs,
        base_spacing_yd=args.spacing,
        base_wind_speed_mph=args.wind,
        n_simulations=args.mc_sims,
        seed=args.seed,
    )

    print(f"\n{'=' * 60}")
    print(f"  Parameter Sensitivity Analysis")
    print(f"  Base: {args.troops:,} troops, {args.area} sq mi, {args.yield_kt} KT")
    print(f"{'=' * 60}")
    print(f"  {'Parameter':<20s} {'Base':>10s}  {'P05':>10s}  {'P50':>10s}  {'P95':>10s}  {'Mean':>10s}  {'Elast%':>8s}")
    print(f"  {'─' * 60}")
    for r in results:
        print(f"  {r.parameter:<20s} {r.baseline_value:>10.1f}  {r.p05:>10.1f}  "
              f"{r.p50:>10.1f}  {r.p95:>10.1f}  {r.mean:>10.1f}  {r.elasticity_pct:>7.2f}%")

    if args.plot:
        from orosim.viz import plot_sensitivity_tornado
        plot_sensitivity_tornado(results, 'sensitivity_tornado.png')
        print(f"\n  Plot saved: sensitivity_tornado.png")

    if args.json:
        with open(args.json, 'w') as f:
            json.dump([r.to_dict() for r in results], f, indent=2, default=str)
        print(f"\n  Results saved to {args.json}")


def cmd_radii(args):
    from orosim.physics import OROPhysics
    from orosim.tactical import OROTactical

    terrain = OROTactical._resolve_terrain(args.terrain)
    radii = OROPhysics.get_damage_radii(args.yield_kt, args.vclass, terrain)
    for zone, r in radii.items():
        r_mi = float(r) / 1760
        area = 3.14159 * r_mi ** 2
        print(f"  {zone:>10s}: {float(r):>8.0f} yd  ({r_mi:.2f} mi, {area:.2f} sq mi)")


def main():
    parser = argparse.ArgumentParser(
        description='ORO-R-2 Tactical Nuclear Effects Simulator (1951)',
        prog='orosim',
    )
    parser.add_argument('--verbose', '-v', action='store_true', help='Enable debug logging')
    sub = parser.add_subparsers(dest='command')

    sim = sub.add_parser('simulate', help='Full strike simulation')
    sim.add_argument('target', help='Target description')
    sim.add_argument('--troops', '-t', type=int, required=True)
    sim.add_argument('--area', '-a', type=float, required=True)
    sim.add_argument('--bombs', '-b', type=int, default=1)
    sim.add_argument('--spacing', '-s', type=float, default=3000.0)
    sim.add_argument('--yield', '-y', dest='yield_kt', type=float, default=40.0)
    sim.add_argument('--delivery', '-d', default='tactical_fighter',
                     choices=['medium_bomber', 'tactical_fighter', 'guided_missile'])
    sim.add_argument('--terrain', default='open', choices=['open', 'urban', 'mountain', 'forest', 'desert'])
    sim.add_argument('--wind', '-w', type=float, default=15.0)
    sim.add_argument('--wind-dir', type=float, default=270.0)
    sim.add_argument('--mc-sims', type=int, default=10000)
    sim.add_argument('--json', help='Save results to JSON')
    sim.add_argument('--plot', action='store_true', help='Generate plots')

    cmp = sub.add_parser('compare', help='Compare multiple strike scenarios')
    cmp.add_argument('targets', nargs='+', help='Target descriptions')
    cmp.add_argument('--troops', '-t', type=int, nargs='+', required=True)
    cmp.add_argument('--areas', '-a', type=float, nargs='+', required=True)
    cmp.add_argument('--bombs', '-b', type=int, nargs='+', default=[1])
    cmp.add_argument('--yields', '-y', type=float, nargs='+', default=[40.0])
    cmp.add_argument('--delivery', '-d', default='tactical_fighter',
                     choices=['medium_bomber', 'tactical_fighter', 'guided_missile'])
    cmp.add_argument('--terrain', default='open', choices=['open', 'urban', 'mountain', 'forest', 'desert'])
    cmp.add_argument('--wind', '-w', type=float, default=15.0)
    cmp.add_argument('--mc-sims', type=int, default=10000)
    cmp.add_argument('--seed', type=int, default=42)
    cmp.add_argument('--json', help='Save results to JSON')
    cmp.add_argument('--plot', action='store_true', help='Generate comparison plot')

    sens = sub.add_parser('sensitivity', help='One-at-a-time parameter sensitivity analysis')
    sens.add_argument('--troops', '-t', type=int, default=22000)
    sens.add_argument('--area', '-a', type=float, default=10.0)
    sens.add_argument('--yield', '-y', dest='yield_kt', type=float, default=40.0)
    sens.add_argument('--vclass', '-v', default='B', choices=['A', 'B', 'C'])
    sens.add_argument('--terrain', default='open', choices=['open', 'urban', 'mountain', 'forest', 'desert'])
    sens.add_argument('--bombs', '-b', type=int, default=1)
    sens.add_argument('--spacing', '-s', type=float, default=3000.0)
    sens.add_argument('--wind', '-w', type=float, default=15.0)
    sens.add_argument('--mc-sims', type=int, default=1000)
    sens.add_argument('--seed', type=int, default=42)
    sens.add_argument('--json', help='Save results to JSON')
    sens.add_argument('--plot', action='store_true', help='Generate tornado plot')

    rad = sub.add_parser('radii', help='Show damage radii')
    rad.add_argument('yield_kt', type=float, nargs='?', default=40.0)
    rad.add_argument('--vclass', '-v', default='B', choices=['A', 'B', 'C'])
    rad.add_argument('--terrain', default='open', choices=['open', 'urban', 'mountain', 'forest', 'desert'])

    bench = sub.add_parser('bench', help='Run performance benchmark')
    bench.add_argument('-n', type=int, default=50000)

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format='%(name)s %(levelname)s: %(message)s',
    )

    try:
        if args.command == 'simulate':
            cmd_simulate(args)
        elif args.command == 'radii':
            cmd_radii(args)
        elif args.command == 'bench':
            cmd_bench(args)
        elif args.command == 'compare':
            cmd_compare(args)
        elif args.command == 'sensitivity':
            cmd_sensitivity(args)
        else:
            parser.print_help()
    except ValidationError as e:
        print(f"\n  VALIDATION ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except OROSIMError as e:
        print(f"\n  SIMULATION ERROR: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()