# Scenario 1: single encrypted image

| Item | Value |
|---|---|
| Started | 2026-11-05 16:00:03 |
| Finished | 2026-11-05 16:08:42 |
| Commit | 32b67a3 |
| Library | OpenFHE 1.6.0, CKKS, ring 2^16, ResNet-20, 21 bootstraps, 19 ReLU of degree 59 |
| Configuration | 1 image, 16 pinned OpenMP threads |
| Inference time (s) | 500.4 |
| Seconds per image | 500.4 |
| Images attempted | 1 |
| Decrypted successfully | 1 |
| Decryption errors | 0 |
| Correct | 1/1 (100.00%) |
| Handgun | 1/1 (100.00%) |
| CPU, mean while the server ran | 21.4% |
| CPU, peak | 33% |
| Server RSS, peak (sampled) | 13.7 GiB |
| Machine RAM used, peak (sampled) | 15.1 GiB |
| Machine swap used, peak | 282 MiB |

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
| `benchmark` | Benchmark reports and per-operation events |
| `data` | Encrypted inputs and encrypted results |
