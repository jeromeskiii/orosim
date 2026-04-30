# OROSIM v2.1.0

[![CI](https://github.com/jeromeskiii/orosim/actions/workflows/ci.yml/badge.svg)](https://github.com/jeromeskiii/orosim/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

ORO-R-2 Tactical Nuclear Effects Simulator (1951) — physics-based modeling with Monte Carlo uncertainty, fallout plume propagation, multi-bomb overlap correction, and terrain modifiers.

Based on declassified ORO-R-2 (Operations Research Office, Johns Hopkins University, 1951): *Employment of Atomic Weapons in the Tactical Support of Ground Operations*.

## Installation

```bash
make setup
source .venv/bin/activate
```

Manual equivalent:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
```

Locked reproducible install (uses `requirements-dev.lock.txt` when present):

```bash
make setup
```

## Usage

### Full Strike Simulation

```bash
orosim simulate "CCF reserve at Taechon" \
  --troops 22000 --area 10 --bombs 6 \
  --delivery tactical_fighter --terrain mountain \
  --mc-sims 10000 --plot --json results.json
```

### Scenario Comparison

```bash
orosim compare \
  --scenario "Light bombers" --delivery light_bomber --troops 15000 --area 5 --bombs 4 \
  --scenario "Heavy bombers" --delivery heavy_bomber --troops 15000 --area 5 --bombs 2
```

### Sensitivity Analysis

```bash
orosim sensitivity --param yield_kt --range 20 100 --steps 9 \
  --troops 22000 --area 10 --bombs 6 --delivery medium_bomber
```

### Damage Radii

```bash
orosim radii 80 --vclass B --terrain urban
```

### Performance Benchmark

```bash
orosim bench -n 50000
```

### Sample Run

```bash
make run
```

This writes `sample_results.json` in the repo root.

### Programmatic API

```python
from orosim import OROPhysics, OROTactical, OROSensitivity
from orosim.exceptions import ValidationError

# Single warhead damage radii
radii = OROPhysics.get_damage_radii(40.0, 'B', 'open')

# Multi-bomb strike with overlap correction
estimate = OROPhysics.calculate_multibomb_casualties(
    troop_count=120000, area_sq_mi=200.0,
    n_bombs=6, spacing_yd=3000, yield_kt=40.0,
    v_class='B', terrain='mountainous',
)
print(f"Dead: {estimate.dead:,}  Injured: {estimate.injured:,}")

# Monte Carlo uncertainty
mc = OROPhysics.monte_carlo_casualties(
    troop_count=22000, area_sq_mi=10.0,
    yield_kt=40.0, v_class='B', n_simulations=10000, seed=42,
)
print(f"90% CI dead: {mc['dead']['p05']:,} — {mc['dead']['p95']:,}")

# Fallout plume
fallout = OROPhysics.calculate_fallout(40.0, wind_speed_mph=15.0, time_hours=3.0)
print(f"Dose rate: {fallout.dose_rate_rads_hr} rads/hr")

# Sensitivity analysis
sens = OROSensitivity.wind_speed_sensitivity(
    base_yield_kt=40.0, wind_range=(5, 50), n_points=10
)
print(f"Dose rate elasticity: {sens.elasticity:.2f}")

# Full integrated simulation
result = OROTactical.simulate_full(
    "CCF march column", 120000, 200.0,
    n_bombs=6, delivery_type='medium_bomber',
    terrain='open', mc_simulations=10000,
)
```

## Architecture

```
orosim/
├── __init__.py        # Public API exports
├── exceptions.py      # ValidationError, SimulationError, ResourceLimitError
├── physics.py         # Core models: scaling, radii, casualties, fallout, MC
├── tactical.py        # Delivery profiles, presence probability, campaign sim
├── viz.py             # Matplotlib: damage zones, fallout plume, MC histogram
├── analysis.py        # Performance benchmark analysis
├── benchmark.py       # Scalar vs vectorized benchmark runner
├── sensitivity.py     # Parameter sensitivity analysis
└── cli.py             # argparse CLI (simulate, compare, sensitivity, radii, bench)
tests/
└── test_orosim.py     # 79 tests
```

## Models

| Model | Description |
|---|---|
| **W^(1/3) scaling** | Weapon effects scale by cube root of yield ratio (Para 15) |
| **Damage radii** | 3-zone model (severe/moderate/light) per vulnerability class (Table I) |
| **Terrain modifiers** | 5 terrains reduce radii by structural absorption factors |
| **Multi-bomb overlap** | Inclusion-exclusion geometric overlap correction for spaced detonations |
| **Fallout plume** | Wayne-Wilton scaling with Gaussian cross-section and t^(-1.2) decay |
| **Monte Carlo UQ** | Beta-distributed casualty rates + yield jitter (±10%), returns 90% CI |
| **Presence probability** | Exponential decay model for intelligence lag (Para 31/32/44) |
| **Sensitivity analysis** | Wind-speed elasticity and parameter sweep tooling |

## Validation

Every public function validates inputs with clear error messages:

```python
from orosim.exceptions import ValidationError, ResourceLimitError

try:
    OROPhysics.calculate_casualties(-5.0, 1000, 40.0)
except ValidationError as e:
    print(e)  # "Validation failed for 'area_sq_mi': must be a positive number"
```

Resource limits protect against accidental DOS:

| Limit | Value | Protects Against |
|---|---|---|
| Max MC simulations | 1,000,000 | CPU exhaustion |
| Max troop count | 10,000,000 | Memory exhaustion |
| Max area | 100,000 sq mi | Memory exhaustion |

## Testing

```bash
make test
```

79 tests covering: input validation (15+), physics scaling, damage radii, casualty calculation, multi-bomb overlap, fallout, Monte Carlo, tactical planning, sensitivity analysis, dataclass serialization, analyzer, and visualization smoke tests.

## Maintenance

Refresh the pinned dependency snapshot after intentionally changing dependencies:

```bash
make lock
```

## License

[MIT](LICENSE)
