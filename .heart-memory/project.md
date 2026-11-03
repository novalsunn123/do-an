# Project

- **Slug:** fhe-weapon-resnet20
- **Library:** OpenFHE 1.0.4, CPU, C++. HEart's reference targets 1.5.1, so check APIs against the 1.0.4 source.
- **Scope:** CKKS inference of a two-class ResNet-20 (Handgun, Knife) on 32x32 RGB crops. The client holds the secret key; the server only evaluates.
- **Input:** normalized pixels `(x / 255 - 0.5) / 0.5`, in slots. Activation range: see `build.md`.
- **Output:** 2 logits in slots 0 and 1.
- **Parameters:** experiment 1 `generate_context(16, 52, 48, 2, 3, 3, 59, true)`, FLEXIBLEAUTO, sparse ternary.
- **Circuit:** 21 bootstraps and 19 ReLU per image.
- **References:** `/home/ubuntu/HE/fhe-optimization-context.md`, `/home/ubuntu/HE/update_time.md`, `FHEBackend-batch-limit/build.md`.
