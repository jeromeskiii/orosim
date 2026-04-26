import time
import numpy as np
import csv
import os
from orosim.tactical import OROTactical

def run_benchmark(n_targets=10000):
    print(f"--- OROSIM Scalability Benchmark (N={n_targets:,}) ---")
    
    # Generate random targets
    targets = []
    for i in range(n_targets):
        is_march = np.random.rand() > 0.5
        targets.append({
            'desc': f"Target {i} {'march' if is_march else 'static'}",
            'count': np.random.randint(500, 5000),
            'area': np.random.uniform(5, 50),
            'yield': 40.0
        })

    # Scalar Test
    start = time.perf_counter()
    res_scalar = OROTactical.simulate_campaign(targets, 'tactical_fighter')
    scalar_time = time.perf_counter() - start
    print(f"Scalar path:     {scalar_time:.4f}s ({n_targets/scalar_time:,.0f} targets/sec)")

    # Vectorized Test
    start = time.perf_counter()
    res_vector = OROTactical.simulate_campaign_vectorized(targets, 'tactical_fighter')
    vector_time = time.perf_counter() - start
    print(f"Vectorized path: {vector_time:.4f}s ({n_targets/vector_time:,.0f} targets/sec)")
    
    speedup = scalar_time / vector_time
    print(f"\nSpeedup: {speedup:.1f}x")

    # Save to CSV
    file_exists = os.path.isfile('bench_results.csv')
    with open('bench_results.csv', 'a', newline='') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(['n_targets', 'scalar_time', 'vector_time', 'speedup', 'timestamp'])
        writer.writerow([n_targets, scalar_time, vector_time, speedup, time.time()])
    print("\nResults saved to bench_results.csv")

    # Accuracy check (first target)
    print(f"\nVerification (Target 0):")
    print(f"  Scalar:     Dead={res_scalar[0]['expected_total_dead']}, Prob={res_scalar[0]['presence_probability']}")
    print(f"  Vectorized: Dead={res_vector[0]['expected_total_dead']}, Prob={res_vector[0]['presence_probability']}")

if __name__ == "__main__":
    run_benchmark(50000)
