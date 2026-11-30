#!/bin/sh
# The one way to start the worker: frames on stdin and stdout, nothing else in or out (docs/container.md).
# --init: the worker's kill timer is a default-action signal, which process 1 ignores.
# --pull never: a missing image is an error, never a download of an unknown one by that name.
exec docker run --pull never --init --rm -i \
  --network none \
  --read-only --tmpfs /tmp:noexec,nosuid,nodev,size=64m \
  --cap-drop ALL --security-opt no-new-privileges \
  --user 65532:65532 \
  --pids-limit 64 --memory 1g --memory-swap 1g --cpus 2 \
  --log-driver none \
  "$@" "${OCR_READER_WORKER_IMAGE:-ocr-reader-worker}"
