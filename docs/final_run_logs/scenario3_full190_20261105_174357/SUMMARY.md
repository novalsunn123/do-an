# Scenario 3: full validation set

| Item | Value |
|---|---|
| Started | 2026-11-05 17:43:57 |
| Finished | 2026-11-05 23:30:57 |
| Commit | 32b67a3 |
| Library | OpenFHE 1.6.0, CKKS, ring 2^16, ResNet-20, 21 bootstraps, 19 ReLU of degree 59 |
| Configuration | 16 images at once, each pinned to its own 2 CPUs |
| Seconds per image | 105.796 |
| Images attempted | 190 |
| Decrypted successfully | 190 |
| Decryption errors | 0 |
| Correct | 174/190 (91.58%) |
| Handgun | 89/100 (89.00%) |
| Knife | 85/90 (94.44%) |
| CPU, mean while the server ran | 66.8% |
| CPU, peak | 87% |
| Server RSS, peak (sampled) | 25.8 GiB |
| Machine RAM used, peak (sampled) | 27.1 GiB |
| Machine swap used, peak | 568 MiB |

## Misclassified images

- `Handgun/2002_0.png`
- `Handgun/2012_0.png`
- `Handgun/2016_1.png`
- `Handgun/2026_0.png`
- `Handgun/2044_0.png`
- `Handgun/2055_0.png`
- `Handgun/2055_1.png`
- `Handgun/2055_3.png`
- `Handgun/2059_0.png`
- `Handgun/2071_0.png`
- `Handgun/2078_0.png`
- `Knife/4141_1.png`
- `Knife/4149_3.png`
- `Knife/4149_4.png`
- `Knife/4149_7.png`
- `Knife/4156_0.png`

## Files

| File | Contents |
|---|---|
| `console.log` | What was displayed on screen |
| `runner_full.log` | Complete output of the batch runner |
| `steps.log` | Every traced step (bootstrap, ReLU, convolution, keys, I/O) |
| `resources.csv` | Machine CPU, RAM, swap and server RSS over time |
| `threads.csv` | CPU load, core and state of every server thread over time |
| `cpu_cores.csv` | Load of every CPU core over time |
| `environment.txt` | Machine, build, commit and settings |
| `results.csv` | Logits, prediction and timing per image |
| `images` | One step log per image |
| `benchmark` | Benchmark reports and per-operation events |
| `staged` | Raw output of the batch runner, per batch |
