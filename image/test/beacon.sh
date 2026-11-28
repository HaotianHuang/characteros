#!/bin/bash
# Every few seconds, say on the console what is running. Once the desktop is up, send one
# small screenshot as base64 so the boot can be looked at from outside the machine.
out=/dev/console
# An emulated PC (no hardware virtualisation) runs everything many times slower.
patience=1; grep -qi 'hypervisor' /proc/cpuinfo && ! [ -e /dev/kvm ] && [ "$(uname -m)" = x86_64 ] && patience=4
sleep 20
while true; do
  uid=$(id -u player 2>/dev/null)
  echo "CHARACTEROS-BEACON $(date +%T) v$(cat /usr/share/characteros/VERSION 2>/dev/null) greetd=$(systemctl is-active greetd) sway=$(pgrep -c -x sway) shell=$(pgrep -fc 'shell/[p]uppet.py') chard=$(pgrep -fc 'python3 -m [c]hard') player=${uid:-none}" > $out
  if [ -n "$uid" ] && pgrep -x sway > /dev/null && [ ! -f /run/beacon-shot ]; then
    up=$(( $(date +%s) - $(stat -c %Y /proc/$(pgrep -x sway | head -1)) ))
    sock=$(ls /run/user/$uid/wayland-* 2>/dev/null | grep -v lock | head -1)
    if [ "$up" -ge 45 ] && [ -n "$sock" ] && runuser -u player -- env XDG_RUNTIME_DIR=/run/user/$uid \
        WAYLAND_DISPLAY="$(basename "$sock")" grim -s 0.5 -t jpeg -q 60 /tmp/beacon-shot.jpg 2> /tmp/beacon-grim.err; then
      { echo "CHARACTEROS-SHOT-BEGIN"; base64 -w 120 /tmp/beacon-shot.jpg; echo "CHARACTEROS-SHOT-END"; } > $out
      touch /run/beacon-shot
    elif [ "$up" -ge 45 ]; then
      echo "CHARACTEROS-BEACON grim: $(head -c 200 /tmp/beacon-grim.err 2>/dev/null)" > $out
    fi
  fi
  if [ -f /var/lib/characteros-update-rehearsed ] && [ ! -f /run/beacon-checked ] && [ -f /run/beacon-shot ]; then
    # Back up after the rehearsed update: which version is this, and is the child's world still here?
    touch /run/beacon-checked
    kept="name=$(cat /var/home/player/.config/characteros/name 2>/dev/null || echo LOST)"
    kept="$kept drawing=$([ -f /var/home/player/.local/share/characteros/characters/doodle/pack.json ] && echo kept || echo LOST)"
    kept="$kept pictures=$(ls /var/home/player/Pictures/saved 2>/dev/null | wc -l) cast=$(grep -c . /var/home/player/.config/characteros/cast 2>/dev/null)"
    echo "CHARACTEROS-UPDATE now running version $(cat /usr/share/characteros/VERSION); $kept; $(bootc status 2>/dev/null | grep -i -m1 'booted\|image' | xargs | head -c 120)" > $out
    echo "CHARACTEROS-UPDATE desktop after it: greetd=$(systemctl is-active greetd) shell=$(pgrep -fc 'shell/[p]uppet.py') chard=$(pgrep -fc 'python3 -m [c]hard')" > $out
    echo "CHARACTEROS-UPDATE done" > $out
  fi
  if [ -f /run/beacon-shot ] && [ ! -f /run/beacon-checked ]; then
    # Once, after the desktop is up: the things that can only be checked on a booted machine.
    touch /run/beacon-checked
    set_zone=$(runuser -u player -- sudo -n /usr/share/characteros/desktop/household-set \
      --changes '{"timezone": "Australia/Melbourne"}' 2>&1 | head -c 120; echo "rc=${PIPESTATUS[0]}")
    echo "CHARACTEROS-CHECK timezone: $set_zone now=$(date +%Z) file=$(grep -c Melbourne /etc/characteros/household.json)" > $out
    other=$(runuser -u player -- sudo -n /usr/bin/id 2>&1 | head -c 60)
    echo "CHARACTEROS-CHECK sudo-anything-else: ${other:-nothing}" > $out
    echo "CHARACTEROS-CHECK dns: $(resolvectl dns 2>&1 | tr '\n' '|' | head -c 300)" > $out
    echo "CHARACTEROS-CHECK lookup: $(resolvectl query -4 example.com 2>&1 | head -1 | head -c 120)" > $out
    echo "CHARACTEROS-CHECK family-filter: $(resolvectl query -4 nudity.testcategory.com 2>&1 | head -1 | head -c 120) (0.0.0.0 means refused)" > $out
    echo "CHARACTEROS-CHECK chromium-policy: $(python3 -c 'import json; print(len(json.load(open("/etc/chromium/policies/managed/characteros.json"))), "keys")' 2>&1 | head -c 80)" > $out
    echo "CHARACTEROS-CHECK disk: $(lsblk -dno SIZE "$(findmnt -no SOURCE /sysroot | sed 's/p\?[0-9]*$//')" 2>&1 | head -1) drive, $(df -h --output=size,avail /sysroot 2>&1 | tail -1 | xargs) root" > $out
    echo "CHARACTEROS-CHECK apps: $(rpm -q --qf '%{NAME} ' chromium tuxpaint gcompris-qt mousepad Thunar wireplumber brightnessctl 2>&1 | head -c 200)" > $out
    echo "CHARACTEROS-CHECK sound: $(runuser -u player -- env XDG_RUNTIME_DIR=/run/user/$uid wpctl status 2>&1 | head -3 | tr '\n' '|' | head -c 160)" > $out
    # Then use it as a child would (image/test/checks.py), and send a second picture of the result.
    sway_sock=$(ls /run/user/$uid/sway-ipc.*.sock 2>/dev/null | head -1)
    runuser -u player -- env HOME=/var/home/player XDG_RUNTIME_DIR=/run/user/$uid SWAYSOCK="$sway_sock" \
      WAYLAND_DISPLAY="$(basename "$sock")" CHARACTEROS_CHECK_PATIENCE="${patience:-1}" \
      timeout 1500 python3 -u /usr/libexec/characteros-checks.py companion 2>&1 < /dev/null | while read -r line; do
        echo "CHARACTEROS-CHECK ${line:0:300}" > $out
      done
    if runuser -u player -- env XDG_RUNTIME_DIR=/run/user/$uid WAYLAND_DISPLAY="$(basename "$sock")" \
        timeout 30 grim -s 0.5 -t jpeg -q 60 /tmp/beacon-companion.jpg 2> /dev/null; then
      { echo "CHARACTEROS-COMPANION-BEGIN"; base64 -w 120 /tmp/beacon-companion.jpg; echo "CHARACTEROS-COMPANION-END"; } > $out
    fi
    # Then the same computer, set up for a child by a grown-up: the family checks.
    python3 -c 'import json; p="/etc/characteros/household.json"; d=json.load(open(p)); d.update(audience="kid"); json.dump(d, open(p, "w"), indent=2)'
    echo "CHARACTEROS-CHECK set up for a child: $(grep -c kid /etc/characteros/household.json)" > $out
    pkill -f 'python3 -m [c]hard'; sleep $((15 * ${patience:-1}))
    runuser -u player -- env HOME=/var/home/player XDG_RUNTIME_DIR=/run/user/$uid SWAYSOCK="$sway_sock" \
      WAYLAND_DISPLAY="$(basename "$sock")" CHARACTEROS_CHECK_PATIENCE="${patience:-1}" \
      timeout 2400 python3 -u /usr/libexec/characteros-checks.py family 2>&1 < /dev/null | while read -r line; do
        echo "CHARACTEROS-CHECK ${line:0:300}" > $out
      done
    if runuser -u player -- env XDG_RUNTIME_DIR=/run/user/$uid WAYLAND_DISPLAY="$(basename "$sock")" \
        timeout 30 grim -s 0.5 -t jpeg -q 60 /tmp/beacon-after.jpg 2> /dev/null; then
      { echo "CHARACTEROS-AFTER-BEGIN"; base64 -w 120 /tmp/beacon-after.jpg; echo "CHARACTEROS-AFTER-END"; } > $out
    fi
    echo "CHARACTEROS-CHECK done" > $out
    # Last, rehearse an update, if the test registry on the Mac has a next version waiting:
    # fetch it, restart into it, and (on the way back up, below) say what survived.
    next="192.168.5.2:5055/characteros-test:next"
    if [ ! -f /var/lib/characteros-update-rehearsed ] && \
       curl -fs -m 8 http://192.168.5.2:5055/v2/characteros-test/tags/list 2>/dev/null | grep -q '"next"'; then
      echo "CHARACTEROS-UPDATE from version $(cat /usr/share/characteros/VERSION): fetching $next" > $out
      # The system's own updater does the fetching, exactly as its daily timer would.
      if systemctl start characteros-update.service > /tmp/update.log 2>&1 && bootc status 2>/dev/null | grep -qi staged; then
        touch /var/lib/characteros-update-rehearsed
        echo "CHARACTEROS-UPDATE the updater fetched it for the next start; timer: $(systemctl is-enabled characteros-update.timer), stock auto-restart: $(systemctl is-enabled bootc-fetch-apply-updates.timer 2>&1)" > $out
        echo "CHARACTEROS-UPDATE turning off and on again, as a family would" > $out
        systemctl reboot
      else
        echo "CHARACTEROS-UPDATE FAILED: $(journalctl -u characteros-update -n 4 --no-pager -o cat 2>/dev/null | tr '\n' '|' | head -c 300)" > $out
      fi
    else
      echo "CHARACTEROS-UPDATE not rehearsed (no next version on offer)" > $out
    fi
  fi
  if ! pgrep -x sway > /dev/null; then
    echo "CHARACTEROS-BEACON greetd-log: $(journalctl -u greetd -n 3 --no-pager -o cat 2>/dev/null | tr '\n' '|' | head -c 400)" > $out
  fi
  sleep 12
done
