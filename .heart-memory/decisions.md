# Decisions

## 2026-11-05

- **Moved to OpenFHE 1.6.0 with gcc, not clang.** clang was slower for bootstrap with many images at once (49 to 53 s against 43 s).
- **Raising firstMod alone hurts.** With scale 48, firstMod 54 gave 9.0 bits against 10.4 at 52, and 58 throws. Raising scale and firstMod together (52 and 56) reached about 15 bits.
- **Depth is `9 + GetBootstrapDepth(budget, dist) - 1`.** That keeps bootstrap output at depth - 9, which the circuit's constants assume.
- **Tuned scales are the default.** Chosen by logit error and domain margin, not validation accuracy.
- **Dropped:** transparent huge pages (no gain), BSGS downsample, one-encode-per-batch, batch 20.

## 2026-11-02

- **Decryption is randomised on purpose.** OpenFHE 1.0.4 adds Gaussian noise in `CKKSPackedEncoding::Decode`. Compare logits only as means of repeated decryptions (30 used so far).
- **True original is tag `baseline` (`babcf36`).** Built at `/home/ubuntu/HE/fhe-original-build` for timing and logit comparisons. `baseline-metrics` is no longer the reference for "original".
- **Optimized build moves logits by about 0.004** against the original, versus an FHE error of about 0.105 against the plaintext reference. Checked on one image only.

## 2026-11-01

- **A/B baseline is tag `baseline-metrics`, not `baseline`.** The original commit writes no benchmark files. `baseline-metrics` only adds measurement, so it can stand in for the original in timing and logit comparisons.
- **Plaintext cache is safe to share.** In 1.0.4, `MorphPlaintext` copies the plaintext element before `SetFormat`, so `EvalMult` does not change a cached plaintext.
- **Old bootstrap precomputations stay in memory.** `m_FHE` is protected in `SchemeBase`, so `m_bootPrecomMap` cannot be reached through the public API. `malloc_trim` is used instead.
- **Fast-rotation hoisting extended to corners.** The corners reuse the left and right ciphertexts through a second decomposition. Only +-1 and +-width rotations are used, so no new keys are needed.

## 2026-11-02 (later)

- **NATIVEOPT+TCM OpenFHE kept as a separate prefix, not installed over `/usr/local`.** It takes the CPU-specific flags of the build host, so it must be rebuilt after any host change.
- **Run order for A/B timing:** sequential, one process at a time, profiler off, same `input.bin`.
