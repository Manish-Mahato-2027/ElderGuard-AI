"""Fall detector: logistic regression trained on SYNTHETIC data (demo only)."""
import math, random

def features(peak_g, stillness_s, tilt_deg):
    return [1.0, peak_g / 4, min(stillness_s, 30) / 30, tilt_deg / 90]

def _sigmoid(z):
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1 + ez)

def train(n=1500, epochs=60, lr=0.3, seed=7):
    r, data = random.Random(seed), []
    for _ in range(n):
        if r.random() < 0.5:  # fall
            data.append((features(r.uniform(2.2, 5), r.uniform(5, 30), r.uniform(55, 90)), 1))
        else:                 # daily activity
            data.append((features(r.uniform(0.9, 2.8), r.uniform(0, 8), r.uniform(0, 60)), 0))
    w = [0.0] * 4
    for _ in range(epochs):
        for x, y in data:
            err = _sigmoid(sum(a * b for a, b in zip(w, x))) - y
            w = [a - lr * err * b for a, b in zip(w, x)]
    return w

WEIGHTS = train()

def fall_probability(peak_g, stillness_s, tilt_deg):
    return _sigmoid(sum(a * b for a, b in zip(WEIGHTS, features(peak_g, stillness_s, tilt_deg))))
