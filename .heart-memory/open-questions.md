# Open questions

- Timing noise is about 0.5% from repeated single-image runs (n=2 to 3). Full-batch and multi-image timing noise is still unknown.
- The logit shift of 0.004 was seen on one image. Check it on a few more images before stating that accuracy is unchanged.

- Full 190-image validation ran on the optimized build: 172/190 = 90.53%, same as the author's figure. Per-image agreement with the original build has not been compared.
- `build.md` reports max |pre-ReLU| of 2.264. Measured on `outputs_fhe_selected/best.pt`: 1.907 on train, 1.388 on validation. The tuned scales use the measured values. Where 2.264 came from is unknown.
- All round 3 numbers are single runs. No independent test set exists, and the validation set was used to pick between the two scale sets by logit error. [需人工确认]
- Hand-counted level usage should be checked against the benchmark level trace before starting #8 or #15.
- Image-level parallelism now matches sequential md5 on 4 images (2, 3, 4 workers) and 10 images at once ran clean. Not yet tried: 12-14 images at once, other inner thread counts, repeat runs for noise.
- Author's machine reaches 345 s/image; this host takes 707 s sequential and 152 s/image with 10 images at once. Single runs only, no noise estimate.
- Handgun/2002_0.png is also wrong in the plaintext model, so it is a model error (checked 2026-11-05).
