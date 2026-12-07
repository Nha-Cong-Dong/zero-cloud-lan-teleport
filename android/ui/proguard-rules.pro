# Quy tắc giữ mã khi bật R8 cho bản phát hành ZCL Teleport Android v2.0.0.

-keepattributes *Annotation*,Signature,InnerClasses,EnclosingMethod

# Giữ lớp thực thể và bộ tuần tự hóa kotlinx.serialization
-keepclassmembers class * {
    static <fields>;
    static ** Companion;
}
-keep,includedescriptorclasses class io.github.tungkernel.teleport.core.** { *; }
-keepclassmembers class kotlinx.serialization.json.** { *; }
-dontwarn kotlinx.serialization.**

# BouncyCastle ECDSA P-256 & X.509
-dontwarn org.bouncycastle.**
-keep class org.bouncycastle.jcajce.provider.** { *; }
-keep class org.bouncycastle.asn1.** { *; }
-keep class org.bouncycastle.jce.provider.** { *; }

# Kotlin Coroutines
-dontwarn kotlinx.coroutines.**

# Điểm vào Android (Activity & Foreground Service)
-keep class io.github.tungkernel.teleport.ui.MainActivity { *; }
-keep class io.github.tungkernel.teleport.app.TeleportService { *; }
