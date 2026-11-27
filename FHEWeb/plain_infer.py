#!/usr/bin/env python3
"""Runs the plaintext ResNet-20 on one 32x32 image and prints the two logits as JSON.

Same checkpoint and same normalisation as the encrypted run. Used by the web page only to compare
the encrypted result with the unencrypted model. Needs torch and torchvision (the .venv-fhe python).
"""
import json
import sys
from pathlib import Path

TRAIN = Path(__file__).resolve().parent.parent / "LowMemoryFHEWeaponResNet20_v1" / "training"
sys.path.insert(0, str(TRAIN))

import torch                                                                   # noqa: E402
from PIL import Image                                                          # noqa: E402
from torchvision import transforms                                             # noqa: E402
from resnet20 import ResNet20                                                  # noqa: E402


def main():
    torch.set_num_threads(2)
    checkpoint = torch.load(TRAIN / "outputs_fhe_selected" / "best.pt", map_location="cpu", weights_only=False)
    model = ResNet20(num_classes=2)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()
    transform = transforms.Compose([transforms.ToTensor(), transforms.Normalize((0.5,) * 3, (0.5,) * 3)])
    index = checkpoint["class_to_idx"]
    with torch.inference_mode():
        logits = model(transform(Image.open(sys.argv[1]).convert("RGB")).unsqueeze(0))[0]
    handgun, knife = logits[index["Handgun"]].item(), logits[index["Knife"]].item()
    print(json.dumps({"handgun": handgun, "knife": knife, "prediction": "Handgun" if handgun >= knife else "Knife"}))


if __name__ == "__main__":
    main()
