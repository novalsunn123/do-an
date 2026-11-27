#!/usr/bin/env bash
# Stand-in for FHEClient and FHEServer in tests. Replays a recorded trace quickly.
HERE="$(dirname "$0")"
case "$1" in
    generate_keys)
        echo "Ciphertexts depth: 24, available multiplications: 7"
        echo "Context built, generating keys..."
        mkdir -p ../keys_exp1 ../server_keys_exp1
        for f in crypto-context.txt public-key.txt mult-keys.txt rot_rotations-layer1.bin; do
            head -c 3000 /dev/urandom > "../keys_exp1/$f"; cp "../keys_exp1/$f" "../server_keys_exp1/$f"
        done
        echo secret > ../keys_exp1/secret-key.txt
        echo 'EvalMult keys have been serialized'
        echo 'Rotation keys "rotations-layer1.bin" have been serialized'
        sleep 1.4 ;;
    encrypt) python3 "$HERE/fake_cipher.py" "$4" 3; echo "Encrypted image saved to $4" ;;
    decrypt) printf 'Handgun: 4.30241\nKnife: -4.29705\nPrediction: Handgun\n' ;;
    infer)
        # like the real FHEServer: needs the packed weights and ../weights relative to its working directory
        case "$PWD" in *job_*) [ -e packed-weights.bin ] && [ -e ../weights ] || { echo "Cannot open packed weight archive: packed-weights.bin"; exit 1; } ;; esac
        echo "Encrypted ResNet20 classification started."
        while IFS= read -r line; do echo "$line"; sleep "${FAKE_DELAY:-0.01}"; done < "$HERE/steps_sample.log"
        python3 "$HERE/fake_cipher.py" "$4" 2 ;;
    *) echo "unknown command" >&2; exit 1 ;;
esac
