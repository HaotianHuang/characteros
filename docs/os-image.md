# The OS image

[← All docs](README.md)

> **Untested on real hardware.** The bootable image has only been booted in virtual machines. Writing it to a disk erases that disk. To try CharacterOS, use the VM in the [quickstart](../README.md#try-it) instead.

```bash
limactl shell characteros image/build-disk.sh        # the image, then a bootable disk
limactl shell characteros image/build-disk.sh test   # with a boot beacon on the serial console
image/test/boot.sh                                   # on the Mac: boot that disk, print its self-checks
```

## On a real computer

```bash
limactl shell characteros image/build-disk.sh amd64         # a disk image for an ordinary 64-bit PC
limactl shell characteros image/test/boot-amd64.sh          # boot the test variant in an emulated PC
```

`~/characteros-disk-amd64/image/disk.raw` (inside the VM) is a whole 10 GB disk for a UEFI PC.
Written to a spare drive or a USB stick with `dd`, it is the installed system; there is no
installer yet. The test variant has been booted in an emulated PC (QEMU, UEFI, one virtio
graphics card): it logs in, draws the desktop and passes the same self-checks as the Mac
build, including opening YouTube, Khan Academy, Google Docs, Instagram, X and Netflix in its
browser and fetching the films module (the browser then reports protected playback as
available; an actual Netflix film has not been watched on it, which needs an account). It has **not** been run on real hardware, so graphics drivers, Wi-Fi, sound, the
laptop keys and sleep are untested there.

![The x86-64 image a moment after booting in an emulated PC](../image/first-boot-amd64.jpg)

## Keeping it up to date

A browser that falls behind is how "it won't load YouTube any more" happens, so the system
updates as a whole. Once a day `characteros-update.timer` runs `/usr/libexec/characteros-update`,
which fetches a newer image if there is one and sets it aside for the next start; it never
restarts the computer itself. The previous system is kept, and the boot menu can go back to
it. A pet mentions it the first time the desktop starts on the newer one.

```bash
limactl shell characteros image/publish.sh ghcr.io/you/characteros:latest     # build today's and publish it
CHARACTEROS_UPDATE_FROM=ghcr.io/you/characteros:latest image/build-disk.sh    # disks that follow that place
```

Rehearsed here against a registry on this machine: a disk on version 1 ran its own updater,
was turned off and on, and came up on version 2 with the desktop running and the child's
name, drawing, pictures and cast all still there. What does not exist yet is the published
image itself and the weekly job that rebuilds it; without those an installed computer has
nowhere to update from.

`image/Containerfile` is a bootc image: Fedora, the packages in `vm/packages.txt`, this
repository read-only under `/usr/share/characteros`, one account (`player`) that logs
straight in to the desktop, and sudo rules for exactly two commands: the site-block helper
and the household-settings helper.

The test variant tests itself and reports on the serial console
(`~/.lima/characteros-boot/serialv.log`), which is how a boot is checked without logging in:
`CHARACTEROS-BEACON` lines, a screenshot, and `CHARACTEROS-CHECK` lines. First the system
(the time-zone helper works through sudo and nothing else does, the family resolver refuses a
test site, the disk has grown to fill its drive, sound is running). Then `image/test/checks.py`
uses the desktop as a child would: answers the name question, opens every app on the dock,
brings a drawing to life, plays hide and seek and throws the ball.

`image/first-boot.jpg` at the top of this page is the first screenshot; this is the second,
taken after the checks:

![The booted image after its own checks: the drawing that came to life, mid-hop](../image/after-checks.jpg)
