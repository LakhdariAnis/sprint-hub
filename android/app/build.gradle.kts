plugins {
    id("com.android.application") version "9.5.3"
    id("org.jetbrains.kotlin.plugin.compose") version "2.5.0"
}

// The key scripts/release-apk.sh makes, outside the repository. An update installs only over the same key.
val keys = File(System.getenv("SPRINT_HUB_KEYS") ?: (System.getProperty("user.home") + "/.config/sprint-hub"))

android {
    namespace = "dev.anis.sprinthub"
    // Compose 1.13 needs it, the app itself targets 36.
    compileSdk { version = release(37) { minorApiLevel = 2 } }
    defaultConfig {
        applicationId = "dev.anis.sprinthub"
        minSdk = 29
        targetSdk = 36
        versionCode = 1
        versionName = "0.8.0"
    }
    signingConfigs {
        if (File(keys, "apk.p12").isFile) {
            create("release") {
                storeFile = File(keys, "apk.p12")
                storeType = "pkcs12"
                storePassword = File(keys, "apk.pass").readText().trim()
                keyAlias = "sprint-hub"
                keyPassword = storePassword
            }
        }
    }
    buildTypes {
        debug {
            applicationIdSuffix = ".debug" // stands beside the real one: it has the page with all parts
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            // Without the key the APK is for the emulator only: build the phone's with scripts/release-apk.sh.
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
        }
    }
    lint {
        warningsAsErrors = true
        // These change when Google releases something, not when the code does.
        disable += setOf("AndroidGradlePluginVersion", "GradleDependency", "NewerVersionAvailable", "OldTargetApi")
    }
    testOptions.unitTests.all {
        val fixtures = rootDir.resolve("../tests/fixtures/phone")
        it.systemProperty("fixtures", fixtures.path)
        it.inputs.dir(fixtures) // else a changed example file does not run the tests again
    }
}

// Speed comes first: only these two. JSON, pictures and file watching are part of Android.
dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.activity:activity-compose:1.13.1")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20261213") // android.jar has only empty stubs of it
}
