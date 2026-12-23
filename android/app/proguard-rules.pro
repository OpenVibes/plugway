# kotlinx.serialization ships its own keep rules for generated serializers; these cover the annotations it reads.
-keepattributes RuntimeVisibleAnnotations,AnnotationDefault,InnerClasses
-dontwarn org.conscrypt.**
-dontwarn org.bouncycastle.**
-dontwarn org.openjsse.**
-dontwarn javax.annotation.**
