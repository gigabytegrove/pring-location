#!/bin/sh
# Usage: build-apk.sh          build the signed APK into /apk
#        build-apk.sh test     run the app's tests and lint
set -eu
cd "$(dirname "$0")"
if [ "${1:-}" = test ]; then exec ./gradlew --no-daemon testDebugUnitTest lintDebug; fi

if [ ! -f /signing/signing.properties ]; then
  if [ -f /signing/pring.jks ]; then echo "signing/pring.jks exists but signing.properties is missing. Restore it; a new key would break updates." >&2; exit 1; fi
  echo "Creating this server's signing key in ./signing. Back that folder up: updates only install if they use the same key."
  umask 077
  PASS=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
  keytool -genkeypair -keystore /signing/pring.jks -storetype PKCS12 -alias pring -keyalg RSA -keysize 3072 -validity 36500 \
    -storepass "$PASS" -keypass "$PASS" -dname "CN=Pring" 2>/dev/null
  echo "password=$PASS" > /signing/signing.properties
fi
./gradlew --no-daemon -Ppring.appName="${PRING_NAME:-Pring}" assembleRelease
cp app/build/outputs/apk/release/app-release.apk /apk/pring.apk.new
chmod 644 /apk/pring.apk.new && mv /apk/pring.apk.new /apk/pring.apk
echo "Built apk/pring.apk. Phones can download it from your Pring server now."
