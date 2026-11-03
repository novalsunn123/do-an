# Rules

- Do not trade accuracy for speed. The user excluded options #12 to #17 of the optimization list.
- The server must never hold or use the secret key.
- Do not modify `.github/`, `CICD/` or `AGENTS.md` during ordinary source work.
- Never commit keys, weights, ciphertexts, checkpoints or build output.
- Compare runs only on the same host, keyset and images. Report differences smaller than run-to-run noise as no measurable change.
- Record every code change in `/home/ubuntu/HE/update_time.md`.
- List everything installed on the machine in `/home/ubuntu/HE/requirements.md`.
