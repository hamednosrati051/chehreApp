#!/bin/bash
# Rebuilds the ChehreSaz release APKs (v25, bazaar + myket).
# Signing passwords are read from the workspace specs file at build time and
# passed to Gradle via environment variables (the signing config's
# System.getenv fallback). Values are never printed, never committed, and
# never written to any other file by this script.
set -e
SPECS="$HOME/workspace/chehre-release-specs.txt"
export CHEHRE_STORE_PASSWORD="$(grep '^Store password: ' "$SPECS" | sed 's/^Store password: //')"
export CHEHRE_KEY_PASSWORD="$(grep '^Key password: ' "$SPECS" | sed 's/^Key password: //')"
if [ -z "$CHEHRE_STORE_PASSWORD" ] || [ -z "$CHEHRE_KEY_PASSWORD" ]; then
  echo "ERROR: passwords not found in specs file" >&2
  exit 1
fi
cd "$HOME/workspace/chehreApp/android"
export JAVA_HOME="$HOME/Android/jdk-17" ANDROID_HOME="$HOME/Android/Sdk" GRADLE_OPTS="-Xmx1536m"
"$HOME/Android/gradle-8.9/bin/gradle" assembleBazaarRelease assembleMyketRelease --offline --no-daemon --max-workers=1
