#!/bin/sh
# Usage: build-apk.sh          build the signed APK into /apk, if anything changed
#        build-apk.sh force    build it even if nothing changed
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
old() { sed -n "s/.*\"$1\": *\"\{0,1\}\([^\",}]*\).*/\1/p" /apk/pring.json 2>/dev/null | head -1; }
SOURCE=$( { echo "${PRING_NAME:-Pring}"; find . ../server/static -type f ! -path '*/build/*' ! -path '*/.gradle/*' ! -path '*/.kotlin/*' | LC_ALL=C sort | xargs sha256sum; } | sha256sum | cut -c1-64)
if [ "${1:-}" != force ] && [ -f /apk/pring.apk ] && [ "$(old source)" = "$SOURCE" ]; then
  echo "The app is already up to date: $(old name) ($(old code))."; exit 0
fi

# What only the installer can change. The version and the interface are left out on purpose; see Ui.kt.
NATIVE=$( { echo "${PRING_NAME:-Pring}"; find . -type f ! -path '*/build/*' ! -path '*/.gradle/*' ! -path '*/.kotlin/*' ! -path './app/src/test/*' ! -name build-apk.sh ! -name Dockerfile | LC_ALL=C sort | xargs sha256sum; } | sha256sum | cut -c1-12)
CODE=$(( $(date +%s) / 60 ))
LAST=$(old code); if [ "${LAST:-0}" -ge "$CODE" ]; then CODE=$((LAST + 1)); fi
./gradlew --no-daemon -Ppring.appName="${PRING_NAME:-Pring}" -Ppring.versionCode="$CODE" -Ppring.native="$NATIVE" assembleRelease
OUT=app/build/outputs/apk/release
PACKAGE=$(sed -n 's/.*"applicationId": *"\([^"]*\)".*/\1/p' $OUT/output-metadata.json | head -1)
NAME=$(sed -n 's/.*"versionName": *"\([^"]*\)".*/\1/p' $OUT/output-metadata.json | head -1)
cp $OUT/app-release.apk /apk/pring.apk.new
printf '{"code": %s, "name": "%s", "sha256": "%s", "size": %s, "package": "%s", "native": "%s", "source": "%s"}\n' "$CODE" "$NAME" \
  "$(sha256sum /apk/pring.apk.new | cut -c1-64)" "$(wc -c < /apk/pring.apk.new | tr -d ' ')" "$PACKAGE" "$NATIVE" "$SOURCE" > /apk/pring.json.new
chmod 644 /apk/pring.apk.new /apk/pring.json.new
mv /apk/pring.apk.new /apk/pring.apk && mv /apk/pring.json.new /apk/pring.json
echo "Built $NAME ($CODE). Phones pick it up from your Pring server by themselves."
