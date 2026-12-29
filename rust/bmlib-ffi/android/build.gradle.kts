// bmlib — shared library for biomedical literature tools
// Copyright (C) 2024-2026 Dr Horst Herb
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

// bmlib for Android, published as org.bmlib:bmlib-android. Its Kotlin, libraries
// and notices are written to generated/ by scripts/build-android.sh, which is
// the way to build this project.

import com.vanniktech.maven.publish.AndroidSingleVariantLibrary
import org.gradle.api.tasks.testing.logging.TestExceptionFormat
import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    // bmlibrarian_lite's versions: an older Kotlin compiler cannot read a much
    // newer one's output. maven-publish 0.36.0 and later need Kotlin 2.2.
    id("com.android.library") version "8.13.2"
    id("org.jetbrains.kotlin.android") version "2.0.21"
    id("com.vanniktech.maven.publish") version "0.35.0"
}

val bmlibVersion = providers.gradleProperty("bmlibVersion").get()
val generated = layout.projectDirectory.dir("generated")
val jnaVersion = "5.19.1"

android {
    namespace = "org.bmlib.ffi"
    compileSdk = 36
    defaultConfig {
        minSdk = 26
        consumerProguardFiles("consumer-rules.pro")
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    sourceSets.named("main") {
        kotlin.srcDir(generated.dir("kotlin"))
        jniLibs.srcDir(generated.dir("jniLibs"))
        assets.srcDir(generated.dir("assets"))
    }
    testOptions.unitTests.all {
        it.systemProperty("jna.library.path", generated.dir("host").asFile.absolutePath)
        // Another build's library is another result.
        it.inputs.dir(generated.dir("host"))
        for (name in listOf("BMLIB_EXPECT_VERSION", "BMLIB_EXPECT_COMMIT")) {
            it.inputs.property(name, System.getenv(name) ?: "")
        }
        it.testLogging { exceptionFormat = TestExceptionFormat.FULL }
    }
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

dependencies {
    // `api`: public classes of the bindings extend JNA's.
    api("net.java.dev.jna:jna:$jnaVersion@aar")
    // The bindings carry its @RequiresApi, which nothing reads at run time.
    compileOnly("androidx.annotation:annotation:1.9.1")
    testImplementation("net.java.dev.jna:jna:$jnaVersion")
    testImplementation("junit:junit:4.13.2")
}

mavenPublishing {
    configure(
        AndroidSingleVariantLibrary(
            variant = "release",
            sourcesJar = true,
            publishJavadocJar = true,
        )
    )
    publishToMavenCentral()
    // Central refuses an unsigned upload; a local build needs no key.
    if (providers.gradleProperty("signingInMemoryKey").isPresent) signAllPublications()
    coordinates("org.bmlib", "bmlib-android", bmlibVersion)
    pom {
        name.set("bmlib for Android")
        description.set(
            "Biomedical literature tools: JATS articles, retraction status and a shared paper library."
        )
        inceptionYear.set("2024")
        url.set("https://github.com/hherb/bmlib")
        licenses {
            license {
                name.set("AGPL-3.0-or-later")
                url.set("https://www.gnu.org/licenses/agpl-3.0.txt")
                distribution.set("repo")
            }
        }
        developers {
            developer {
                id.set("hherb")
                name.set("Horst Herb")
                url.set("https://github.com/hherb")
            }
        }
        scm {
            url.set("https://github.com/hherb/bmlib")
            connection.set("scm:git:https://github.com/hherb/bmlib.git")
            developerConnection.set("scm:git:ssh://git@github.com/hherb/bmlib.git")
        }
    }
}
