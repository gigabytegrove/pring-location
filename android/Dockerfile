# Builds the signed APK. Nothing Android-related needs to be installed on the host.
FROM eclipse-temurin:21-jdk-jammy
ARG CMDLINE_TOOLS=17093898
ENV ANDROID_HOME=/opt/android GRADLE_USER_HOME=/cache/gradle PRING_SIGNING=/signing/signing.properties
RUN apt-get update && apt-get install -y --no-install-recommends unzip curl && rm -rf /var/lib/apt/lists/* \
 && mkdir -p $ANDROID_HOME/cmdline-tools \
 && curl -fsSL -o /tmp/t.zip https://dl.google.com/android/repository/commandlinetools-linux-${CMDLINE_TOOLS}_latest.zip \
 && unzip -q /tmp/t.zip -d /tmp/t && mv /tmp/t/cmdline-tools $ANDROID_HOME/cmdline-tools/latest && rm -rf /tmp/t /tmp/t.zip \
 && yes | $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager --licenses > /dev/null \
 && $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager "platforms;android-36" "build-tools;35.0.0" "platform-tools" > /dev/null
WORKDIR /src/android
COPY server/static /src/server/static
COPY android .
RUN chmod +x build-apk.sh gradlew
ENTRYPOINT ["/src/android/build-apk.sh"]
