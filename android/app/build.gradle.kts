plugins {
    id("com.android.application") version "9.5.3"
    id("org.jetbrains.kotlin.plugin.compose") version "2.5.0"
}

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
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            signingConfig = signingConfigs.getByName("debug") // TODO(1221): its own key
        }
    }
    lint {
        warningsAsErrors = true
        // These change when Google releases something, not when the code does.
        disable += setOf("AndroidGradlePluginVersion", "GradleDependency", "NewerVersionAvailable", "OldTargetApi")
    }
    testOptions.unitTests.all { it.systemProperty("fixtures", rootDir.resolve("../tests/fixtures/phone").path) }
}

// Speed comes first: only these two. JSON, pictures and file watching are part of Android.
dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.activity:activity-compose:1.13.1")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20261213") // android.jar has only empty stubs of it
}
