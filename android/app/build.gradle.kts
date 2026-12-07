plugins {
    alias(libs.plugins.android.library)
    alias(libs.plugins.kotlin.android)
}

android {
    namespace = "io.github.tungkernel.teleport.app"
    compileSdk = 35

    defaultConfig {
        minSdk = 29
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    testOptions {
        unitTests.all { test ->
            val pythonExe =
                System.getProperty("teleport.pythonExe")
                    ?: System.getenv("TELEPORT_PYTHON_EXE")
                    ?: ""
            if (pythonExe.isNotBlank()) {
                test.systemProperty("teleport.pythonExe", pythonExe)
            }
            val repoRoot = rootProject.projectDir.parentFile.absolutePath
            test.systemProperty("teleport.repoRoot", repoRoot)
            test.testLogging {
                events("failed")
                exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL
                showStandardStreams = true
            }
        }
    }
}

dependencies {
    implementation(project(":core"))
    implementation(project(":trust"))
    implementation(project(":net"))
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.androidx.core.ktx)

    testImplementation(libs.junit4)
}
