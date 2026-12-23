#!/usr/bin/env bash
# The CEO app (app/), built into a Mac .app in one command, on the Mac that will run it. From the kernel's folder:
#
#     tools/app.sh          # asks on the terminal before it installs Rust, when cargo is missing
#     tools/app.sh --yes    # installs Rust, when missing, without asking
#
# It installs tauri-cli at the one version below when `cargo tauri --version` says another, makes the bundle's
# icons from app/icon.svg, and builds with `cargo tauri build`. When this Mac's keychain holds a "Developer ID
# Application" identity (CEO_APP_IDENTITY names one when there are several), the app is signed with it, with the
# hardened runtime; when notarytool credentials are stored as a keychain profile (`xcrun notarytool
# store-credentials ceo-app`, or the name in CEO_APP_NOTARY_PROFILE), it notarizes the app and staples the ticket.
# Without an identity the build is unsigned and local. The build maps this home folder to /build and this checkout to
# /src in the paths rustc writes into the binary. The bundle is built once, unsigned, and checked: one that still holds
# either path stops there, before anything is signed, and codesign signs only that checked bundle. After the build it runs tools/menubar.sh, which puts the menu bar's plugin (app/menubar/) where SwiftBar
# runs it, so the app and its menu bar come from one commit. The app finds the kernel at run time by kernel-checkout
# in the CEO home, which install.sh writes, and this script where it names no kernel yet; no path
# of it is built in. It ends by printing the .app's path; nothing is published.
set -euo pipefail

TAURI_CLI=2.12.4  # the one tauri-cli this app is built with
RUSTUP="curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y"
root=$(cd "$(dirname "$0")/.." && pwd)
answer=
for arg in "$@"; do
  case $arg in
    --yes) answer=yes ;;
    *) echo "tools/app.sh takes only --yes, not $arg" >&2; exit 2 ;;
  esac
done

if [ "$(uname -s)" != Darwin ]; then
  echo "tools/app.sh builds the CEO app on macOS only, and this system is $(uname -s)" >&2
  exit 1
fi

# Rust, by its official rustup installer, only once the owner says so.
cargo_env="${CARGO_HOME:-$HOME/.cargo}/env"
if ! command -v cargo >/dev/null 2>&1 && [ -f "$cargo_env" ]; then
  . "$cargo_env"
fi
if ! command -v cargo >/dev/null 2>&1; then
  if [ "$answer" != yes ]; then
    if [ ! -t 0 ]; then
      echo "tools/app.sh needs Rust and has no terminal to ask on: install it with $RUSTUP, or run tools/app.sh --yes" >&2
      exit 1
    fi
    read -r -p "cargo is missing. Install Rust now with the official rustup installer (https://sh.rustup.rs)? [y/N] " answer
    case $answer in
      [yY]*) ;;
      *) echo "Nothing was installed. Rust installs with: $RUSTUP" >&2; exit 1 ;;
    esac
  fi
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
  . "$cargo_env"
fi

if [ "$(cargo tauri --version 2>/dev/null || true)" != "tauri-cli $TAURI_CLI" ]; then
  cargo install tauri-cli --version "=$TAURI_CLI" --locked
fi

cd "$root/app"
cargo tauri icon icon.svg --output src-tauri/icons

# The signing identity: a "Developer ID Application" one of this keychain, or the one CEO_APP_IDENTITY names.
identity=${CEO_APP_IDENTITY:-}
if [ -z "$identity" ]; then
  found=$(security find-identity -v -p codesigning 2>/dev/null \
    | sed -n 's/.*"\(Developer ID Application: [^"]*\)".*/\1/p' | sort -u)
  if [ "$(printf '%s' "$found" | grep -c .)" -gt 1 ]; then
    echo "This keychain holds several Developer ID Application identities; name one in CEO_APP_IDENTITY:" >&2
    printf '%s\n' "$found" >&2
    exit 1
  fi
  identity=$found
fi
profile=${CEO_APP_NOTARY_PROFILE:-ceo-app}

# Tauri's bundler would sign with APPLE_SIGNING_IDENTITY, in a build nothing had checked, and notarize with its own
# credentials: all stay unset here, and this script signs the checked bundle and notarizes with the keychain profile.
unset APPLE_SIGNING_IDENTITY APPLE_CERTIFICATE APPLE_CERTIFICATE_PASSWORD APPLE_ID APPLE_PASSWORD APPLE_TEAM_ID \
  APPLE_API_ISSUER APPLE_API_KEY APPLE_API_KEY_PATH

# Rust's trim takes every Unicode White_Space off a piece's ends; in a byte locale [:space:] knows only the ASCII ones,
# so the rest are spelled as their UTF-8 bytes.
blanks=(' ' $'\t' $'\n' $'\v' $'\f' $'\r' $'\xc2\x85' $'\xc2\xa0' $'\xe1\x9a\x80' $'\xe2\x80\x80' $'\xe2\x80\x81'
  $'\xe2\x80\x82' $'\xe2\x80\x83' $'\xe2\x80\x84' $'\xe2\x80\x85' $'\xe2\x80\x86' $'\xe2\x80\x87' $'\xe2\x80\x88'
  $'\xe2\x80\x89' $'\xe2\x80\x8a' $'\xe2\x80\xa8' $'\xe2\x80\xa9' $'\xe2\x80\xaf' $'\xe2\x81\x9f' $'\xe3\x80\x80')
trim_as_cargo() {
  local piece=$1 blank more=1
  while [ "$more" = 1 ]; do
    more=0
    for blank in "${blanks[@]}"; do
      case $piece in "$blank"*) piece=${piece#"$blank"}; more=1 ;; esac
      case $piece in *"$blank") piece=${piece%"$blank"}; more=1 ;; esac
    done
  done
  printf '%s' "$piece"
}

# rustc writes the source paths of every crate into its binary as panic locations, which `strip` leaves in. The
# remaps turn this home folder and this checkout into /build and /src, whoever builds. The flags travel in
# CARGO_ENCODED_RUSTFLAGS, split by the 0x1f byte, because RUSTFLAGS splits at spaces and a path may hold one. The
# caller's own flags stay first, and a RUSTFLAGS of theirs is split as cargo splits it: at the space byte alone, each
# piece trimmed, the empty ones dropped, so a tab inside a flag stays inside it. The checkout's remap comes last: rustc
# applies the last match, and the checkout may sit inside the home folder. Cargo hands rustc physical paths, so the
# checkout is named by `pwd -P`.
sep=$(printf '\037')
checkout=$(cd "$root" && pwd -P)
flags=${CARGO_ENCODED_RUSTFLAGS:-}
if [ -z "$flags" ]; then
  rest=${RUSTFLAGS:-}
  while [ -n "$rest" ]; do
    word=${rest%% *}
    case $rest in *' '*) rest=${rest#* } ;; *) rest= ;; esac
    word=$(trim_as_cargo "$word")
    if [ -n "$word" ]; then flags=${flags:+$flags$sep}$word; fi
  done
fi
CARGO_ENCODED_RUSTFLAGS=${flags:+$flags$sep}--remap-path-prefix=$HOME=/build${sep}--remap-path-prefix=$checkout=/src
export CARGO_ENCODED_RUSTFLAGS

# The app ships as a public download: one that still holds a build path goes no further.
refuse_build_paths() {
  local leaks= hits path file
  for path in "$HOME" "$checkout"; do
    hits=$(LC_ALL=C grep -rlaF -e "$path" "$app") || [ $? -eq 1 ]  # 1 is no match; 2 is a file grep could not read
    if [ -n "$hits" ]; then
      while IFS= read -r file; do
        leaks="$leaks  ${file#"$app"/} holds $path"$'\n'
      done <<< "$hits"
    fi
  done
  if [ -n "$leaks" ]; then
    printf 'The built app still holds a build path, so it is not notarized or installed:\n%s' "$leaks" >&2
    exit 1
  fi
}

# The bundler signs while it bundles, and a second build can differ from the one checked: the app is built once, unsigned,
# and the bundle checked is the bundle signed. Anything older in the bundle folder is cleared first, so the check reads
# the app this build made.
bundles="$root/app/src-tauri/target/release/bundle/macos"
rm -rf "$bundles"
# The helper that hears him goes into the bundle too (tauri.conf.json, files). Built for older Macs as well: there it says that it needs macOS 26.
swiftc -target "$(uname -m)-apple-macos12.0" -o src-tauri/listen/listen src-tauri/listen/listen.swift
cargo tauri build --bundles app --no-sign
app=$(ls -d "$bundles"/*.app | head -1)
refuse_build_paths

local_note="a locally built app carries no quarantine and opens on the Mac that built it"
if [ -z "$identity" ]; then
  echo "An unsigned local build: this keychain holds no Developer ID Application identity; $local_note."
else
  for part in "$app/Contents/MacOS/listen" "$app"; do  # what stands inside first; both hold the right to the microphone
    codesign --force --options runtime --timestamp --entitlements src-tauri/entitlements.plist --sign "$identity" "$part"
  done
  codesign --verify --deep --strict "$app"
  if xcrun notarytool history --keychain-profile "$profile" >/dev/null 2>&1; then
    zipped="$(mktemp -d)/app.zip"
    ditto -c -k --keepParent "$app" "$zipped"
    xcrun notarytool submit "$zipped" --keychain-profile "$profile" --wait
    xcrun stapler staple "$app"
    echo "Signed as $identity, with the hardened runtime, notarized and stapled."
  else
    echo "Signed as $identity, not notarized: no notarytool keychain profile $profile" \
      "(xcrun notarytool store-credentials $profile); $local_note."
  fi
fi
# The app finds the kernel it runs tools/reach.py from when it runs, never by a path built into it: this checkout, in
# kernel-checkout of the CEO home ($CEO_HOME, an empty one counting as unset, else ~/.ceo, as ceo_base.home() reads it).
# A file that already names a kernel stays: this checkout may be a scratch clone, and install.sh names the lasting one.
ceo_home=${CEO_HOME:-$HOME/.ceo}
case $ceo_home in "~") ceo_home=$HOME ;; "~/"*) ceo_home=$HOME/${ceo_home#"~/"} ;; esac
mkdir -p "$ceo_home"
name=kernel-checkout
named=$(cat "$ceo_home/$name" 2>/dev/null || true)
if [ "$named" != "$checkout" ] && [ "${named#/}" != "$named" ] && [ -f "$named/tools/reach.py" ]; then
  echo "$ceo_home/$name still names $named: to use this checkout instead, run $checkout/install.sh."
else
  printf '%s\n' "$checkout" > "$ceo_home/.$name.$$"
  mv -f "$ceo_home/.$name.$$" "$ceo_home/$name"
fi
"$root/tools/menubar.sh"
echo "$app"
