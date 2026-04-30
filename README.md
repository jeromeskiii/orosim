# OROSIM v2.1.0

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

Locked reproducible install:

```bash
make setup
```

This uses [requirements-dev.lock.txt](/Users/jm4/Desktop/orosim/requirements-dev.lock.txt) when present, then installs the local package in editable mode without re-resolving dependencies.

## Usage

### Full Strike Simulation

```bash
python3 -m orosim.cli simulate "CCF reserve at Taechon" \
  --troops 22000 --area 10 --bombs 6 \
  --delivery tactical_fighter --terrain mountain \
  --mc-sims 10000 --plot --json results.json
```

### Damage Radii

```bash
python3 -m orosim.cli radii 80 --vclass B --terrain urban
```

### Performance Benchmark

From the repo root:

```bash
python3 -m orosim.cli bench -n 50000
```

### Sample Run

```bash
make run
```

This writes `sample_results.json` in the repo root.

### Programmatic API

```python
from orosim import OROPhysics, OROTactical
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
├── exceptions.py      # ValidationError, SimulationError, etc.
├── physics.py         # Core models: scaling, radii, casualties, fallout, MC
├── tactical.py        # Delivery profiles, presence probability, campaign sim
├── viz.py             # Matplotlib: damage zones, fallout plume, MC histogram
├── analysis.py        # Performance benchmark analysis
├── benchmark.py       # Scalar vs vectorized benchmark runner
└── cli.py             # argparse CLI (simulate, radii, bench)
tests/
└── test_orosim.py     # 53 tests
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

## Validation

Every public function validates inputs:

```python
from orosim.exceptions import ValidationError

try:
    OROPhysics.calculate_casualties(-5.0, 1000, 40.0)
except ValidationError as e:
    print(e)  # "Validation failed for 'area_sq_mi': must be a positive number"
```

## Testing

```bash
make test
```

## Maintenance

Refresh the pinned dependency snapshot after intentionally changing dependencies:

```bash
make lock
```

53 tests covering: input validation (12), physics scaling (3), damage radii (6), casualty calculation (4), multi-bomb overlap (6), fallout (4), Monte Carlo (3), tactical planning (7), dataclass serialization (4), analyzer (2), visualization smoke (2).

## Fun Fact — J. Robert Oppenheimer

The physics models in this simulator are grounded in the same era as the Manhattan Project, led by **J. Robert Oppenheimer** (1904–1967).

Oppenheimer was a theoretical physicist at UC Berkeley who became Scientific Director of the Los Alamos Laboratory. He oversaw the design and construction of the first atomic bombs — Trinity (test), Little Boy (uranium gun-type), and Fat Man (plutonium implosion).

**The implosion problem**: The plutonium bomb couldn't use a simple gun-type design because Pu-240 contamination would cause pre-detonation. Oppenheimer's team had to invent *implosion lens* technology — 32 precisely shaped explosive lenses that compress a plutonium core symmetrically to supercriticality in microseconds. This was considered nearly impossible. They pulled it off.

On July 16, 1945, watching the Trinity test from 10,000 yards, Oppenheimer recalled a line from the Bhagavad Gita: *"Now I am become Death, the destroyer of worlds."*

He later opposed the hydrogen bomb and was stripped of his security clearance in 1954 during the McCarthy era. In 2022, the U.S. government formally vacated that decision, acknowledging the process had been a "flawed proceeding."
