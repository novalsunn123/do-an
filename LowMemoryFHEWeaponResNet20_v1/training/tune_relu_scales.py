#!/usr/bin/env python3
"""Choose per-ReLU scales for the encrypted ResNet-20 and simulate them in plaintext.

The server computes relu(x) as (1/s) * P(s*x), where P is the degree 59 Chebyshev interpolant of
ReLU on [-1, 1]. A larger s divides approximation and bootstrap errors by less, so s should be as
large as the data allow while s*x stays inside [-1, 1]. Ranges come from the training set only, so
the validation set is not used to choose the scales. Gaussian noise at each ReLU input stands in
for bootstrap error; it is calibrated so the current scales reproduce the logit error measured on
the encrypted run.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from numpy.polynomial import chebyshev
from torch.utils.data import DataLoader
from torchvision import datasets, transforms

from resnet20 import ResNet20

NAMES = ["stem"] + [
    f"{stage}.{block}.{part}" for stage in ("layer1", "layer2", "layer3")
    for block in range(3) for part in ("conv1", "residual")
]
CURRENT = [0.90, 1.00, 0.52, 0.55, 0.36, 0.63, 0.42, 0.57, 0.40, 0.76, 0.37, 0.63, 0.25,
           0.63, 0.40, 0.57, 0.33, 0.69, 0.10]


def forward(model, x, activation):
    """Run the model, sending each pre-ReLU tensor through activation(index, tensor)."""
    index = 0
    x = activation(index, model.stem[1](model.stem[0](x)))
    for stage in (model.layer1, model.layer2, model.layer3):
        for block in stage:
            index += 1
            middle = activation(index, block.bn1(block.conv1(x)))
            index += 1
            x = activation(index, block.bn2(block.conv2(middle)) + block.shortcut(x))
    return model.fc(model.pool(x).flatten(1))


def make_polynomial_activation(scales, degree, sigma, generator):
    coefficients = chebyshev.chebinterpolate(lambda v: np.maximum(v, 0.0), degree)
    weights = torch.tensor(coefficients, dtype=torch.float64)

    def clenshaw(v):
        # Values outside [-1, 1] are not clamped, because the encrypted circuit does not clamp them.
        b1 = torch.zeros_like(v)
        b2 = torch.zeros_like(v)
        for c in weights.flip(0)[:-1]:
            b1, b2 = 2 * v * b1 - b2 + c, b1
        return v * b1 - b2 + weights[0]

    def activation(index, tensor):
        s = scales[index]
        v = tensor.double() * s
        if sigma > 0:
            v = v + sigma * torch.randn(v.shape, generator=generator, dtype=torch.float64)
        return (clenshaw(v) / s).float()

    return activation


def evaluate(model, loader, scales, degree, sigma, seed, reference=None):
    generator = torch.Generator().manual_seed(seed)
    activation = make_polynomial_activation(scales, degree, sigma, generator)
    correct = total = 0
    outputs = []
    with torch.inference_mode():
        for images, labels in loader:
            logits = forward(model, images, activation)
            correct += (logits.argmax(1) == labels).sum().item()
            total += labels.numel()
            outputs.append(logits)
    logits = torch.cat(outputs)
    error = None if reference is None else (logits - reference).abs().mean().item()
    return correct, total, error, logits


def collect_ranges(model, loader):
    maxima = [0.0] * len(NAMES)

    def activation(index, tensor):
        maxima[index] = max(maxima[index], tensor.abs().max().item())
        return torch.relu(tensor)

    correct = total = 0
    outputs = []
    with torch.inference_mode():
        for images, labels in loader:
            logits = forward(model, images, activation)
            correct += (logits.argmax(1) == labels).sum().item()
            total += labels.numel()
            outputs.append(logits)
    return maxima, correct, total, torch.cat(outputs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, default=Path("outputs_fhe_selected/best.pt"))
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--margin", type=float, nargs="+", default=[0.70, 0.80, 0.90])
    parser.add_argument("--degree", type=int, default=59)
    parser.add_argument("--target-logit-error", type=float, default=0.105)
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--out", type=Path, default=Path("relu_scales.json"))
    args = parser.parse_args()

    torch.set_num_threads(8)
    checkpoint = torch.load(args.checkpoint, map_location="cpu", weights_only=False)
    model = ResNet20(num_classes=len(checkpoint["class_to_idx"]))
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()
    transform = transforms.Compose([
        transforms.ToTensor(), transforms.Normalize((0.5, 0.5, 0.5), (0.5, 0.5, 0.5))])
    train = DataLoader(datasets.ImageFolder(args.data_dir / "train", transform=transform), batch_size=128)
    val = DataLoader(datasets.ImageFolder(args.data_dir / "val", transform=transform), batch_size=128)

    train_max, train_correct, train_total, _ = collect_ranges(model, train)
    val_max, val_correct, val_total, plain = collect_ranges(model, val)
    print(f"plain ReLU: train {train_correct}/{train_total}, val {val_correct}/{val_total}")
    print("activation\ttrain_max\tval_max\tcurrent_s\tcurrent_s*val_max")
    for i, name in enumerate(NAMES):
        print(f"{name}\t{train_max[i]:.3f}\t{val_max[i]:.3f}\t{CURRENT[i]:.2f}\t{CURRENT[i] * val_max[i]:.3f}")

    # Calibrate the noise on the current scales against the encrypted logit error.
    low, high = 0.0, 0.1
    for _ in range(12):
        sigma = (low + high) / 2
        _, _, error, _ = evaluate(model, val, CURRENT, args.degree, sigma, 0, plain)
        if error < args.target_logit_error: low = sigma
        else: high = sigma
    sigma = (low + high) / 2
    print(f"calibrated sigma {sigma:.5f} for mean logit error {args.target_logit_error}")

    candidates = {"current": CURRENT}
    for margin in args.margin:
        candidates[f"margin_{margin:.2f}"] = [min(1.0, margin / m) for m in train_max]

    report = {"names": NAMES, "train_max": train_max, "val_max": val_max, "sigma": sigma, "candidates": {}}
    print("candidate\tnoiseless_val\tnoisy_val_mean\tnoisy_val_min\tmean_logit_error\tmax_s*val_max\tmin_s")
    for label, scales in candidates.items():
        noiseless, _, _, _ = evaluate(model, val, scales, args.degree, 0.0, 0)
        runs = [evaluate(model, val, scales, args.degree, sigma, seed, plain) for seed in range(args.seeds)]
        accuracy = [run[0] for run in runs]
        error = float(np.mean([run[2] for run in runs]))
        peak = max(s * m for s, m in zip(scales, val_max))
        print(f"{label}\t{noiseless}\t{np.mean(accuracy):.1f}\t{min(accuracy)}\t{error:.4f}\t{peak:.3f}\t{min(scales):.3f}")
        report["candidates"][label] = {"scales": scales, "noiseless": noiseless, "noisy": accuracy, "error": error}
    args.out.write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
