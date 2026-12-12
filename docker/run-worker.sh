#!/bin/sh
exec docker run --pull never --init --rm -i \
  --network none \
  --read-only --tmpfs /tmp:noexec,nosuid,nodev,size=64m \
  --cap-drop ALL --security-opt no-new-privileges \
  --user 65532:65532 \
  --pids-limit 64 --memory 1g --memory-swap 1g --cpus 2 \
  --log-driver none \
  "$@" "${OCR_READER_WORKER_IMAGE:-ocr-reader-worker}"
