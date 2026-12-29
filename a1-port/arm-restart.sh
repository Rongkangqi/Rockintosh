#!/bin/sh
# SPDX-License-Identifier: MIT
# Invoked from run-local.sh once, after local preflight. Never initiates a reboot.
set -eu
umask 077
test "$#" = 3
stage=$1
hook=/etc/init.d/S99rockintosh-once
test "$(stat -c %u:%a:%F /etc/init.d)" = 0:755:directory
test "$(readlink -f /etc/init.d)" = /etc/init.d
test "$(cat /proc/1/comm)" = init
test "$(readlink -f "$stage")" = "$stage"
echo "$stage" | grep -Eq '^/userdata/\.a1-local\.[a-zA-Z0-9]{6}$'
test "$(stat -c %u:%a:%F "$stage")" = 0:700:directory
test ! -e "$hook" && test ! -L "$hook" || exit 2
test -f once-init.sh && test ! -L once-init.sh || exit 2
test "$2" -gt 1577836800 && test "$3" -ge 0 || exit 2
base=$(($2 + $(cut -d. -f1 /proc/uptime) - $3))
previous=$(sha256sum /proc/sys/kernel/random/boot_id | cut -d' ' -f1)
manifest=$(sha256sum "$stage/local.sha" | cut -d' ' -f1)
for sha in "$previous" "$manifest"; do echo "$sha" | grep -Eq '^[0-9a-f]{64}$'; done
test "$(wc -c </proc/sys/kernel/random/boot_id)" -eq 37
test "$(stat -c %u:%a:%h "$stage/anchor")" = 0:400:1
chmod 600 "$stage/anchor"
printf '%s 0 1 DSI-1\n' "$base" >"$stage/anchor"
chmod 400 "$stage/anchor"
pending=$(mktemp /etc/init.d/.a1-pending.XXXXXX)
trap 'rm -f "$pending"' EXIT
sed -e "s|@STAGE@|$stage|g" -e "s/@PREVIOUS@/$previous/g" \
    -e "s/@MANIFEST@/$manifest/g" -e "s/@BASE@/$base/g" once-init.sh >"$pending"
sh -n "$pending"
test "$(head -n 1 "$pending")" = '#!/bin/sh'
chmod 700 "$pending"
sync
# Fail without replacing an existing file, symlink, or directory.
ln -T "$pending" "$hook"
rm -f "$pending" || :
sync || :
echo "armed=$stage" || :
