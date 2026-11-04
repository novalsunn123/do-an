#!/usr/bin/env python3
"""Compare decrypted logits from run_image_list.sh or results.csv with the plaintext model.

Usage: compare_logits.py <csv> [<csv> ...]
Prints the mean and largest difference from the plaintext logits and the accuracy of each file.
"""

import csv
import sys
from pathlib import Path

import torch
from PIL import Image
from torchvision import transforms

TRAINING = Path(__file__).resolve().parent.parent / "LowMemoryFHEWeaponResNet20_v1" / "training"
sys.path.insert(0, str(TRAINING))
from resnet20 import ResNet20  # noqa: E402


def main() -> None:
    checkpoint = torch.load(TRAINING / "outputs_fhe_selected" / "best.pt", map_location="cpu", weights_only=False)
    model = ResNet20(num_classes=2)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()
    transform = transforms.Compose([transforms.ToTensor(), transforms.Normalize((0.5, 0.5, 0.5), (0.5, 0.5, 0.5))])
    handgun, knife = checkpoint["class_to_idx"]["Handgun"], checkpoint["class_to_idx"]["Knife"]

    plain = {}
    def plain_logits(name):
        if name not in plain:
            image = Image.open(TRAINING / "data" / "val" / name).convert("RGB")
            with torch.inference_mode():
                output = model(transform(image).unsqueeze(0))[0]
            plain[name] = (output[handgun].item(), output[knife].item())
        return plain[name]

    print("file\timages\tcorrect\tplain_correct\tflips_vs_plain\tmean_abs_error\tmax_abs_error")
    for path in sys.argv[1:]:
        rows = [r for r in csv.DictReader(open(path)) if r.get("handgun_logit")]
        errors, correct, plain_correct, flips = [], 0, 0, 0
        for row in rows:
            name = row["image"]
            truth = row["true_class"]
            p = plain_logits(name)
            f = (float(row["handgun_logit"]), float(row["knife_logit"]))
            errors += [abs(f[0] - p[0]), abs(f[1] - p[1])]
            predicted = "Handgun" if f[0] > f[1] else "Knife"
            plain_predicted = "Handgun" if p[0] > p[1] else "Knife"
            correct += predicted == truth
            plain_correct += plain_predicted == truth
            flips += predicted != plain_predicted
        print(f"{path}\t{len(rows)}\t{correct}\t{plain_correct}\t{flips}\t"
              f"{sum(errors) / len(errors):.4f}\t{max(errors):.4f}")


if __name__ == "__main__":
    main()
