#!/bin/sh
cd "$(dirname "$0")" || exit 1
./macbox run
result=$?
if [ "$result" -ne 0 ]; then
    printf '\nMacBox stopped with status %s. Press Enter to close.\n' "$result"
    read -r answer
fi
exit "$result"
