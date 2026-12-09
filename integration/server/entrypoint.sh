#!/bin/bash
# Fills in what Ubiquiti's installer passes as environment, then hands over to
# the image's own entrypoint, which ends in `exec /sbin/init`.
set -euo pipefail

# The installer makes a random UUID with its version nibble forced to 5; so
# does each container, unless one is given.
if [ -z "${UOS_UUID:-}" ]; then
    UOS_UUID=$(sed 's/./5/15' /proc/sys/kernel/random/uuid)
    export UOS_UUID
fi

# UniFi OS expects one interface named eth0 and restarts in a loop without
# it; podman's `--network pasta:--ns-ifname,eth0` names it so.
if [ ! -e /sys/class/net/eth0 ]; then
    echo "ucli-entrypoint: no eth0; run with --network pasta:--ns-ifname,eth0" >&2
fi

exec /root/uos-entrypoint.sh "$@"
