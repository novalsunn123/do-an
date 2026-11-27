# Scenario 2: 10 encrypted images in parallel

| Item | Value |
|---|---|
| Started | 2026-11-05 16:52:56 |
| Finished | 2026-11-05 17:11:54 |
| Commit | 32b67a3 |
| Library | OpenFHE 1.6.0, CKKS, ring 2^16, ResNet-20, 21 bootstraps, 19 ReLU of degree 59 |
| Configuration | 10 images at once, not pinned to cores |
| Inference time (s) | 1088.4 |
| Seconds per image | 108.8 |
| Images attempted | 10 |
| Decrypted successfully | 10 |
| Decryption errors | 0 |
| Correct | 10/10 (100.00%) |
| Handgun | 5/5 (100.00%) |
| Knife | 5/5 (100.00%) |
| CPU, mean while the server ran | 73.1% |
| CPU, peak | 90% |
| Server RSS, peak (sampled) | 20.1 GiB |
| Machine RAM used, peak (sampled) | 21.8 GiB |
| Machine swap used, peak | 296 MiB |

## Files

| File | Contents |
|---|---|
| `console.log` | What was displayed on screen |
| `server_full.log` | Complete server output |
| `steps.log` | Every traced step (bootstrap, ReLU, convolution, keys, I/O) |
| `resources.csv` | Machine CPU, RAM, swap and server RSS over time |
| `threads.csv` | CPU load, core and state of every server thread over time |
| `cpu_cores.csv` | Load of every CPU core over time |
| `environment.txt` | Machine, build, commit and settings |
| `results.csv` | Logits, prediction and timing per image |
| `images` | One step log per image |
| `benchmark` | Benchmark reports and per-operation events |
| `data` | Encrypted inputs and encrypted results |
