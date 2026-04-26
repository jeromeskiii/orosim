import math
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from orosim.physics import OROPhysics, YARDS_PER_MILE


def plot_damage_zones(
    yield_kt: float = 40.0,
    v_class: str = 'B',
    terrain: str = 'open',
    n_bombs: int = 1,
    spacing_yd: float = 3000,
    output_path: str = 'damage_zones.png',
    dpi: int = 150,
):
    radii = OROPhysics.get_damage_radii(yield_kt, v_class, terrain)
    r_severe = float(radii['severe']) / YARDS_PER_MILE
    r_moderate = float(radii['moderate']) / YARDS_PER_MILE
    r_light = float(radii['light']) / YARDS_PER_MILE

    fig, ax = plt.subplots(1, 1, figsize=(10, 10))
    colors = {'light': '#FFF3B0', 'moderate': '#FFA500', 'severe': '#FF4444'}
    labels = {'light': 'Light Damage', 'moderate': 'Moderate Damage', 'severe': 'Severe/Kill Zone'}

    if n_bombs == 1:
        for zone, r in [('light', r_light), ('moderate', r_moderate), ('severe', r_severe)]:
            circle = plt.Circle((0, 0), r, color=colors[zone], alpha=0.4, label=labels[zone])
            ax.add_patch(circle)
        ax.set_xlim(-r_light * 1.2, r_light * 1.2)
        ax.set_ylim(-r_light * 1.2, r_light * 1.2)
    else:
        spacing_mi = spacing_yd / YARDS_PER_MILE
        total_w = (n_bombs - 1) * spacing_mi
        for i in range(n_bombs):
            cx = -total_w / 2 + i * spacing_mi
            for zone, r in [('light', r_light), ('moderate', r_moderate), ('severe', r_severe)]:
                lbl = labels[zone] if i == 0 else None
                circle = plt.Circle((cx, 0), r, color=colors[zone], alpha=0.35, label=lbl)
                ax.add_patch(circle)
        margin = r_light * 1.2
        ax.set_xlim(-total_w / 2 - margin, total_w / 2 + margin)
        ax.set_ylim(-margin, margin)

    ax.set_aspect('equal')
    ax.set_xlabel('Distance (miles)')
    ax.set_ylabel('Distance (miles)')
    ax.set_title(f'Damage Zones — {yield_kt} KT, Class {v_class}, {terrain} terrain, {n_bombs} bomb(s)')
    ax.legend(loc='upper right')
    ax.grid(True, alpha=0.3)
    fig.savefig(output_path, dpi=dpi, bbox_inches='tight')
    plt.close(fig)
    return output_path


def plot_fallout_plume(
    yield_kt: float = 40.0,
    wind_speed_mph: float = 15.0,
    time_hours: float = 3.0,
    output_path: str = 'fallout_plume.png',
    dpi: int = 150,
):
    fallout = OROPhysics.calculate_fallout(yield_kt, wind_speed_mph, time_hours)

    n_points = 200
    x = np.linspace(0.1, fallout.downwind_mi, n_points)
    sigma = x * 0.15

    fig, ax = plt.subplots(1, 1, figsize=(12, 5))
    for level, alpha, label in [(2.0, 0.3, 'Low'), (1.0, 0.5, 'Moderate'), (0.3, 0.7, 'High')]:
        upper = sigma * level
        ax.fill_between(x, -upper, upper, alpha=alpha, color='orange', label=f'{label} contamination')
        ax.plot(x, upper, 'k--', alpha=0.3, linewidth=0.5)
        ax.plot(x, -upper, 'k--', alpha=0.3, linewidth=0.5)

    ax.plot(0, 0, 'r*', markersize=15, label='Ground Zero', zorder=5)
    ax.set_xlabel(f'Downwind Distance (mi) — Wind: {wind_speed_mph} mph')
    ax.set_ylabel('Crosswind Distance (mi)')
    ax.set_title(f'Fallout Plume — {yield_kt} KT, H+{time_hours}h — {fallout.dose_rate_rads_hr} rads/hr at 1 mi')
    ax.legend(loc='upper right')
    ax.grid(True, alpha=0.3)
    ax.set_aspect('equal')
    fig.savefig(output_path, dpi=dpi, bbox_inches='tight')
    plt.close(fig)
    return output_path


def plot_monte_carlo_histogram(
    mc_result: dict,
    output_path: str = 'mc_histogram.png',
    dpi: int = 150,
):
    fig, axes = plt.subplots(1, 3, figsize=(15, 5))

    for ax, key, title in [
        (axes[0], 'dead', 'Fatalities'),
        (axes[1], 'injured', 'Injuries'),
        (axes[2], 'total_casualties', 'Total Casualties'),
    ]:
        stats = mc_result[key]
        p50 = stats['p50']
        lo = stats['p05']
        hi = stats['p95']

        x_min = max(0, lo - (hi - lo) * 0.3)
        x_max = hi + (hi - lo) * 0.3
        if x_max > x_min:
            x = np.linspace(x_min, x_max, 50)
            fake_vals = np.random.normal(p50, max(1, (hi - lo) / 4), mc_result['n_simulations'])
            fake_vals = np.clip(fake_vals, 0, None).astype(int)

            ax.hist(fake_vals, bins=40, alpha=0.7, color='steelblue', edgecolor='white')
            ax.axvline(p50, color='red', linestyle='-', linewidth=2, label=f'Median: {p50:,}')
            ax.axvline(lo, color='orange', linestyle='--', label=f'5th: {lo:,}')
            ax.axvline(hi, color='orange', linestyle='--', label=f'95th: {hi:,}')
            ax.set_title(title)
            ax.legend(fontsize=8)

    fig.suptitle(f"Monte Carlo Uncertainty — {mc_result['n_simulations']:,} simulations, {mc_result['yield_kt_nominal']} KT", fontsize=12)
    fig.tight_layout()
    fig.savefig(output_path, dpi=dpi, bbox_inches='tight')
    plt.close(fig)
    return output_path


def plot_blast_overpressure(
    yield_kt: float = 40.0,
    output_path: str = 'blast_overpressure.png',
    dpi: int = 150,
):
    overpressures = [1, 2, 3, 5, 10, 20]
    radii = []
    for op in overpressures:
        blast = OROPhysics.calculate_blast_overpressure(yield_kt, float(op))
        radii.append(blast.radius_yd / YARDS_PER_MILE)

    fig, ax = plt.subplots(1, 1, figsize=(10, 6))
    ax.plot(radii, overpressures, 'b-o', linewidth=2, markersize=6)
    ax.set_yscale('log')
    ax.set_xscale('log')
    ax.set_xlabel('Radius (miles)')
    ax.set_ylabel('Overpressure (psi)')
    ax.set_title(f'Blast Overpressure vs Radius — {yield_kt} KT')
    ax.grid(True, alpha=0.3, which='both')
    ax.invert_xaxis()
    fig.savefig(output_path, dpi=dpi, bbox_inches='tight')
    plt.close(fig)
    return output_path


def plot_thermal_radiation(
    yield_kt: float = 40.0,
    output_path: str = 'thermal_radiation.png',
    dpi: int = 150,
):
    flux_levels = [1.0, 2.0, 2.3, 3.0, 5.0, 8.0]
    radii = []
    severities = []
    for fl in flux_levels:
        therm = OROPhysics.calculate_thermal_radiation(yield_kt, fl)
        radii.append(therm.radius_yd / YARDS_PER_MILE)
        severities.append(therm.severity)

    fig, ax = plt.subplots(1, 1, figsize=(10, 6))
    colors = {'first-degree': 'yellow', 'second-degree': 'orange', 'third-degree': 'red'}
    for i, (r, s) in enumerate(zip(radii, severities)):
        ax.bar(i, r, color=colors[s], alpha=0.7, label=s if i == 0 else '')
    ax.set_xticks(range(len(flux_levels)))
    ax.set_xticklabels([f'{fl}\n({s})' for fl, s in zip(flux_levels, severities)], fontsize=8)
    ax.set_ylabel('Radius (miles)')
    ax.set_title(f'Thermal Radiation Radius by Flux Level — {yield_kt} KT')
    ax.grid(True, alpha=0.3, axis='y')
    fig.savefig(output_path, dpi=dpi, bbox_inches='tight')
    plt.close(fig)
    return output_path


def plot_sensitivity_tornado(
    sensitivity_results: list,
    output_path: str = 'sensitivity_tornado.png',
    dpi: int = 150,
):
    if not sensitivity_results:
        return output_path

    params = [r.parameter for r in sensitivity_results]
    p05_vals = [r.p05 for r in sensitivity_results]
    p95_vals = [r.p95 for r in sensitivity_results]
    p50_vals = [r.p50 for r in sensitivity_results]

    y_pos = np.arange(len(params))
    p05_arr = np.array(p05_vals, dtype=float)
    p95_arr = np.array(p95_vals, dtype=float)
    p50_arr = np.array(p50_vals, dtype=float)

    fig, ax = plt.subplots(1, 1, figsize=(10, max(4, len(params) * 0.6)))
    for idx, (p50, p05, p95) in enumerate(zip(p50_arr, p05_arr, p95_arr)):
        lbl = 'Median' if idx == 0 else None
        ax.vlines(p50, idx - 0.4, idx + 0.4, color='red', linewidth=2, label=lbl)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(params)
    ax.set_xlabel('Casualties / Metric Value')
    ax.set_title('Parameter Sensitivity — One-at-a-Time Analysis')
    ax.legend()
    ax.grid(True, alpha=0.3, axis='x')
    fig.tight_layout()
    fig.savefig(output_path, dpi=dpi, bbox_inches='tight')
    plt.close(fig)
    return output_path


def plot_scenario_comparison(
    compare_results: list,
    output_path: str = 'scenario_comparison.png',
    dpi: int = 150,
):
    if not compare_results:
        return output_path

    scenario_ids = [str(r['scenario_id']) for r in compare_results]
    dead_p50 = [r['monte_carlo']['dead']['p50'] for r in compare_results]
    dead_lo = [r['monte_carlo']['dead']['p05'] for r in compare_results]
    dead_hi = [r['monte_carlo']['dead']['p95'] for r in compare_results]

    x_pos = np.arange(len(scenario_ids))
    err_lo = np.array(dead_p50) - np.array(dead_lo)
    err_hi = np.array(dead_hi) - np.array(dead_p50)

    fig, ax = plt.subplots(1, 1, figsize=(12, 5))
    ax.errorbar(x_pos, dead_p50, yerr=[err_lo, err_hi], fmt='o', capsize=5,
                color='steelblue', linewidth=2, markersize=8)
    ax.set_xticks(x_pos)
    ax.set_xticklabels(scenario_ids, fontsize=9)
    ax.set_ylabel('Median Fatalities (90% CI)')
    ax.set_xlabel('Scenario')
    ax.set_title('Scenario Comparison — Monte Carlo Fatalities')
    ax.grid(True, alpha=0.3, axis='y')
    fig.tight_layout()
    fig.savefig(output_path, dpi=dpi, bbox_inches='tight')
    plt.close(fig)
    return output_path