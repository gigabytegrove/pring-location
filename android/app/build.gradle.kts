import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val signing = Properties().apply {
    val f = file(System.getenv("PRING_SIGNING") ?: "../../signing/signing.properties")
    if (f.isFile) { f.inputStream().use(::load); setProperty("dir", f.parent) }
}

android {
    namespace = "com.gigabytegrove.pring"
    compileSdk = 36
    defaultConfig {
        applicationId = "com.gigabytegrove.pring"
        minSdk = 26
        targetSdk = 36
        // build-apk.sh passes the time of the build, so every new build counts as newer.
        versionCode = (providers.gradleProperty("pring.versionCode").orNull ?: "4").toInt()
        // The version is kept with the interface, so a release that changes only the interface leaves the app's own code as it was.
        versionName = Regex("\"version\": *\"([^\"]+)\"").find(file("../../server/static/version.json").readText())!!.groupValues[1]
        // A fingerprint of everything except the interface. Phones install a new build only when this differs from theirs.
        buildConfigField("String", "NATIVE", "\"${providers.gradleProperty("pring.native").orNull ?: "dev"}\"")
        resValue("string", "app_name", providers.gradleProperty("pring.appName").get())
    }
    // The interface is the same one the server shows in a browser, packed into the app.
    sourceSets["main"].assets.srcDir("../../server/static")
    signingConfigs {
        if (signing.containsKey("password")) create("release") {
            storeFile = file(signing.getProperty("dir") + "/pring.jks")
            storePassword = signing.getProperty("password")
            keyAlias = "pring"
            keyPassword = signing.getProperty("password")
        }
    }
    buildTypes { release { signingConfig = signingConfigs.findByName("release") } }
    buildFeatures { buildConfig = true; viewBinding = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    testOptions { unitTests.isIncludeAndroidResources = true }
    lint { warningsAsErrors = false; abortOnError = true }
}
kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

dependencies {
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.appcompat:appcompat:1.7.1")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.webkit:webkit:1.14.0")
    implementation("com.google.android.gms:play-services-location:21.3.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.android.tools.build:apksig:8.11.1")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.16")
    testImplementation("androidx.test:core:1.6.1")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
}
