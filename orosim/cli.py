#!/usr/bin/env python3
"""ORO-R-2 Tactical Nuclear Effects Simulator CLI."""
import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

try:
    from tqdm import tqdm
    HAS_TQDM = True
except ImportError:
    HAS_TQDM = False

from orosim.exceptions import OROSIMError, ValidationError, ResourceLimitError

logger = logging.getLogger(__name__)


def _print_header(result: dict[str, Any]) -> None:
    """Print simulation header."""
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


def _print_point_estimate(est: dict[str, Any]) -> None:
    """Print point estimate results."""
    print(f"\n  {'─' * 56}")
    print(f"  POINT ESTIMATE (with overlap correction)")
    print(f"  {'─' * 56}")
    print(f"  Dead:             {est['dead']:,}")
    print(f"  Injured:          {est['injured']:,}")
    print(f"  Total:            {est['dead'] + est['injured']:,}")
    print(f"  Area Affected:    {est['area_sq_mi']} sq mi")


def _print_monte_carlo(mc: dict[str, Any]) -> None:
    """Print Monte Carlo uncertainty results."""
    print(f"\n  {'─' * 56}")
    print(f"  MONTE CARLO UNCERTAINTY ({mc['n_simulations']:,} runs)")
    print(f"  {'─' * 56}")
    for key in ('dead', 'injured', 'total_casualties'):
        s = mc[key]
        label = key.replace('_', ' ').title()
        print(f"  {label:20s}  Median: {s['p50']:>8,}  90% CI: [{s['p05']:>8,} — {s['p95']:>8,}]")


def _print_fallout(fo: dict[str, Any], lag_hours: int, wind: float, wind_dir: float) -> None:
    """Print fallout results."""
    print(f"\n  {'─' * 56}")
    print(f"  FALLOUT (H+{lag_hours}h, wind {wind} mph @ {wind_dir}°)")
    print(f"  {'─' * 56}")
    print(f"  Downwind:         {fo['downwind_mi']} mi")
    print(f"  Max Width:        {fo['max_width_mi']} mi")
    print(f"  Area:             {fo['area_sq_mi']} sq mi")
    print(f"  Dose Rate:        {fo['dose_rate_rads_hr']} rads/hr")


def _print_blast_overpressure(blast: dict[str, Any]) -> None:
    """Print blast overpressure results."""
    print(f"\n  {'─' * 56}")
    print(f"  BLAST OVERPRESSURE (5 psi reference)")
    print(f"  {'─' * 56}")
    print(f"  Radius:           {blast['radius_yd']:,.0f} yd ({blast['radius_yd']/1760:.2f} mi)")
    print(f"  Overpressure:     {blast['overpressure_psi']} psi")
    print(f"  Reflected:        {blast['reflected_pressure_psi']} psi")


def _print_thermal_radiation(therm: dict[str, Any]) -> None:
    """Print thermal radiation results."""
    print(f"\n  {'─' * 56}")
    print(f"  THERMAL RADIATION")
    print(f"  {'─' * 56}")
    print(f"  Radius:           {therm['radius_yd']:,.0f} yd ({therm['radius_yd']/1760:.2f} mi)")
    print(f"  Flux:             {therm['flux_kcal_cm2_hr']} kcal/cm2/hr")
    print(f"  Severity:          {therm['severity']}")


def _print_crater(crater: dict[str, Any]) -> None:
    """Print crater results."""
    print(f"\n  {'─' * 56}")
    print(f"  CRATER")
    print(f"  {'─' * 56}")
    print(f"  Diameter:          {crater['crater_diameter_ft']:,.0f} ft")
    print(f"  Depth:            {crater['crater_depth_ft']:,.0f} ft")
    print(f"  Lip Height:       {crater['lip_height_ft']:,.0f} ft")
    print(f"{'=' * 60}")


def cmd_bench(args: argparse.Namespace) -> None:
    """Run performance benchmark."""
    from orosim.benchmark import run_benchmark
    
    if HAS_TQDM and args.n > 10000:
        print(f"Running benchmark with {args.n:,} iterations...")
    
    run_benchmark(args.n)


def cmd_simulate(args: argparse.Namespace) -> None:
    """Run full strike simulation with progress indication."""
    from orosim.tactical import OROTactical

    # Show progress for large MC simulations
    if HAS_TQDM and args.mc_sims > 5000:
        print(f"Running simulation with {args.mc_sims:,} Monte Carlo iterations...")
        # Note: Progress bar would need to be integrated into OROTactical.simulate_full
        # For now, we just show a message

    try:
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
    except ResourceLimitError as e:
        print(f"\n  RESOURCE LIMIT ERROR: {e}", file=sys.stderr)
        print(f"  Tip: Reduce --mc-sims to maximum {e.maximum:,}", file=sys.stderr)
        sys.exit(3)

    # Extract result sections
    est = result['point_estimate']
    mc = result['monte_carlo']
    fo = result['fallout']
    blast = result['blast_overpressure']
    therm = result['thermal_radiation']
    crater = result['crater']

    # Print formatted output
    _print_header(result)
    _print_point_estimate(est)
    _print_monte_carlo(mc)
    _print_fallout(fo, result['lag_hours'], args.wind, args.wind_dir)
    _print_blast_overpressure(blast)
    _print_thermal_radiation(therm)
    _print_crater(crater)

    # Save JSON if requested
    if args.json:
        with open(args.json, 'w') as f:
            json.dump(result, f, indent=2, default=str)
        print(f"\n  Results saved to {args.json}")

    # Generate plots if requested
    if args.plot:
        from orosim.viz import (
            plot_damage_zones, plot_fallout_plume,
            plot_blast_overpressure, plot_thermal_radiation
        )
        plot_damage_zones(
            args.yield_kt, result['vulnerability'], 
            result['terrain'], args.bombs, args.spacing, 
            'damage_zones.png'
        )
        plot_fallout_plume(
            args.yield_kt, args.wind, 
            result['lag_hours'], 'fallout_plume.png'
        )
        plot_blast_overpressure(args.yield_kt, 'blast_overpressure.png')
        plot_thermal_radiation(args.yield_kt, 'thermal_radiation.png')
        print(f"  Plots saved: damage_zones.png, fallout_plume.png, "
              f"blast_overpressure.png, thermal_radiation.png")


def cmd_compare(args: argparse.Namespace) -> None:
    """Compare multiple strike scenarios."""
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

    try:
        results = OROTactical.compare_scenarios(scenarios)
    except ResourceLimitError as e:
        print(f"\n  RESOURCE LIMIT ERROR: {e}", file=sys.stderr)
        sys.exit(3)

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


def cmd_sensitivity(args: argparse.Namespace) -> None:
    """Run one-at-a-time parameter sensitivity analysis."""
    from orosim.sensitivity import OROSensitivity

    try:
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
    except ResourceLimitError as e:
        print(f"\n  RESOURCE LIMIT ERROR: {e}", file=sys.stderr)
        sys.exit(3)
        return

    print(f"\n{'=' * 60}")
    print(f"  Parameter Sensitivity Analysis")
    print(f"  Base: {args.troops:,} troops, {args.area} sq mi, {args.yield_kt} KT")
    print(f"{'=' * 60}")
    print(f"  {'Parameter':<20s} {'Base':>10s}  {'P05':>10s}  {'P50':>10s}  "
          f"{'P95':>10s}  {'Mean':>10s}  {'Elast%':>8s}")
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


def cmd_radii(args: argparse.Namespace) -> None:
    """Show damage radii for a given yield."""
    from orosim.physics import OROPhysics
    from orosim.tactical import OROTactical

    terrain = OROTactical._resolve_terrain(args.terrain)
    radii = OROPhysics.get_damage_radii(args.yield_kt, args.vclass, terrain)
    for zone, r in radii.items():
        r_mi = float(r) / 1760
        area = 3.14159 * r_mi ** 2
        print(f"  {zone:>10s}: {float(r):>8.0f} yd  ({r_mi:.2f} mi, {area:.2f} sq mi)")


def main():
    """Main entry point for CLI."""
    parser = argparse.ArgumentParser(
        description='ORO-R-2 Tactical Nuclear Effects Simulator (1951) v2.1.0',
        prog='orosim',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s simulate "CCF reserve" -t 22000 -a 10 --bombs 6 --plot
  %(prog)s radii 80 --vclass B --terrain urban
  %(prog)s bench -n 50000
        """
    )
    parser.add_argument('--verbose', '-v', action='store_true', 
                       help='Enable debug logging')
    parser.add_argument('--version', action='version', version='%(prog)s 2.1.0')
    sub = parser.add_subparsers(dest='command')

    # Simulate command
    sim = sub.add_parser('simulate', help='Full strike simulation')
    sim.add_argument('target', help='Target description')
    sim.add_argument('--troops', '-t', type=int, required=True,
                    help='Number of troops in target area')
    sim.add_argument('--area', '-a', type=float, required=True,
                    help='Target area in square miles')
    sim.add_argument('--bombs', '-b', type=int, default=1,
                    help='Number of bombs (default: 1)')
    sim.add_argument('--spacing', '-s', type=float, default=3000.0,
                    help='Spacing between detonations in yards (default: 3000)')
    sim.add_argument('--yield', '-y', dest='yield_kt', type=float, default=40.0,
                    help='Weapon yield in kilotons (default: 40)')
    sim.add_argument('--delivery', '-d', default='tactical_fighter',
                     choices=['medium_bomber', 'tactical_fighter', 'guided_missile',
                              'light_bomber', 'heavy_bomber', 'attack_aircraft',
                              'atomic_cannon', 'howitzer'],
                     help='Delivery platform (default: tactical_fighter)')
    sim.add_argument('--terrain', default='open',
                     choices=['open', 'urban', 'mountain', 'forest', 'desert'],
                     help='Terrain type (default: open)')
    sim.add_argument('--wind', '-w', type=float, default=15.0,
                    help='Wind speed in mph (default: 15)')
    sim.add_argument('--wind-dir', type=float, default=270.0,
                    help='Wind direction in degrees (default: 270)')
    sim.add_argument('--mc-sims', type=int, default=10000,
                    help='Monte Carlo simulations (default: 10000, max: 1000000)')
    sim.add_argument('--json', help='Save results to JSON file')
    sim.add_argument('--plot', action='store_true', help='Generate visualization plots')

    # Compare command
    cmp = sub.add_parser('compare', help='Compare multiple strike scenarios')
    cmp.add_argument('targets', nargs='+', help='Target descriptions')
    cmp.add_argument('--troops', '-t', type=int, nargs='+', required=True,
                    help='Troop counts for each target')
    cmp.add_argument('--areas', '-a', type=float, nargs='+', required=True,
                    help='Areas for each target (sq mi)')
    cmp.add_argument('--bombs', '-b', type=int, nargs='+', default=[1],
                    help='Bomb counts for each target')
    cmp.add_argument('--yields', '-y', type=float, nargs='+', default=[40.0],
                    help='Yields for each target (KT)')
    cmp.add_argument('--delivery', '-d', default='tactical_fighter',
                     choices=['medium_bomber', 'tactical_fighter', 'guided_missile',
                              'light_bomber', 'heavy_bomber', 'attack_aircraft',
                              'atomic_cannon', 'howitzer'])
    cmp.add_argument('--terrain', default='open',
                     choices=['open', 'urban', 'mountain', 'forest', 'desert'])
    cmp.add_argument('--wind', '-w', type=float, default=15.0)
    cmp.add_argument('--mc-sims', type=int, default=10000)
    cmp.add_argument('--seed', type=int, default=42)
    cmp.add_argument('--json', help='Save results to JSON')
    cmp.add_argument('--plot', action='store_true', help='Generate comparison plot')

    # Sensitivity command
    sens = sub.add_parser('sensitivity', help='Parameter sensitivity analysis')
    sens.add_argument('--troops', '-t', type=int, default=22000)
    sens.add_argument('--area', '-a', type=float, default=10.0)
    sens.add_argument('--yield', '-y', dest='yield_kt', type=float, default=40.0)
    sens.add_argument('--vclass', '-v', default='B', choices=['A', 'B', 'C'])
    sens.add_argument('--terrain', default='open',
                     choices=['open', 'urban', 'mountain', 'forest', 'desert'])
    sens.add_argument('--bombs', '-b', type=int, default=1)
    sens.add_argument('--spacing', '-s', type=float, default=3000.0)
    sens.add_argument('--wind', '-w', type=float, default=15.0)
    sens.add_argument('--mc-sims', type=int, default=1000,
                     help='MC simulations per parameter (default: 1000)')
    sens.add_argument('--seed', type=int, default=42)
    sens.add_argument('--json', help='Save results to JSON')
    sens.add_argument('--plot', action='store_true', help='Generate tornado plot')

    # Radii command
    rad = sub.add_parser('radii', help='Show damage radii for yield')
    rad.add_argument('yield_kt', type=float, nargs='?', default=40.0,
                    help='Weapon yield in kilotons (default: 40)')
    rad.add_argument('--vclass', '-v', default='B', choices=['A', 'B', 'C'],
                    help='Vulnerability class (default: B)')
    rad.add_argument('--terrain', default='open',
                     choices=['open', 'urban', 'mountain', 'forest', 'desert'])

    # Benchmark command
    bench = sub.add_parser('bench', help='Run performance benchmark')
    bench.add_argument('-n', type=int, default=50000,
                      help='Number of iterations (default: 50000)')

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
    except ResourceLimitError as e:
        print(f"\n  RESOURCE LIMIT ERROR: {e}", file=sys.stderr)
        print(f"  Tip: Reduce simulation parameters to stay within limits.", file=sys.stderr)
        sys.exit(3)
    except OROSIMError as e:
        print(f"\n  SIMULATION ERROR: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
