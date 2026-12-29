# Travels in the AAR, so an app's R8 applies it. JNA binds the bindings' native
# methods by reflection and is itself reached from native code: neither may be
# stripped or renamed, or a release build crashes at its first call into Rust.
-keep class com.sun.jna.** { *; }
-keep class * implements com.sun.jna.** { *; }
-keep class org.bmlib.ffi.** { *; }
-dontwarn java.awt.**
