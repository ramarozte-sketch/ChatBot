# Sem mudar nomes: os erros nos registos continuam legiveis e as rotinas ja agendadas (guardadas pelo nome da classe) continuam a funcionar
-dontobfuscate
-keep class pt.rui.chatlocal.** { *; }
-dontwarn org.jspecify.annotations.**
-dontwarn com.google.re2j.**
