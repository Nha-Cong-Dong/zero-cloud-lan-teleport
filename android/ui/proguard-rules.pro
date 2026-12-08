# Quy tắc giữ mã khi bật R8 cho bản phát hành ZCL Teleport Android v2.0.0.

-keepattributes *Annotation*,Signature,InnerClasses,EnclosingMethod

# Tuần tự hóa JSON (dùng JsonObject thủ công, không giữ toàn bộ :core hay mọi Companion)
-keepclassmembers class kotlinx.serialization.json.** { *; }
-dontwarn kotlinx.serialization.**

# BouncyCastle ECDSA P-256 & X.509 (chỉ giữ các gói ASN.1 thực sự dùng trong DeviceIdentity)
-dontwarn org.bouncycastle.**
-keep class org.bouncycastle.asn1.nist.** { *; }
-keep class org.bouncycastle.asn1.sec.** { *; }
-keep class org.bouncycastle.asn1.x9.** { *; }
-keep class org.bouncycastle.asn1.x500.** { *; }
-keep class org.bouncycastle.asn1.x509.** { *; }

# Kotlin Coroutines
-dontwarn kotlinx.coroutines.**

# Điểm vào Android (Activity & Foreground Service)
-keep class io.github.tungkernel.teleport.ui.MainActivity { *; }
-keep class io.github.tungkernel.teleport.app.TeleportService { *; }
