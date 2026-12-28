#!/bin/bash
# Num Android verdadeiro (emulador): o ART verifica todas as classes do APK final, e a app abre e envia uma mensagem.
# A 6.7.5 passou em todos os testes e fechava-se ao enviar: o R8 gerou codigo que o Android recusa (VerifyError), e so um Android o ve.
P=pt.rui.chatlocal; mau=0
adb install -r ChatLocal.apk || exit 1
adb logcat -G 16M; adb logcat -c
adb shell cmd package compile -m speed -f $P
sleep 3
adb logcat -d > verificar.txt
if grep -E "Verification error|failed to verify|Verifier rejected|Soft verification failures|VFY" verificar.txt | grep -F "$P" | cut -c1-600 | grep .; then echo "MAU: o Android recusa codigo deste APK"; mau=1; else echo "OK verificacao do codigo"; fi
adb logcat -c
adb shell pm grant $P android.permission.POST_NOTIFICATIONS
adb root; sleep 3; adb wait-for-device
adb shell monkey -p $P -c android.intent.category.LAUNCHER 1 >/dev/null; sleep 6; adb shell am force-stop $P
# aponta a app para o portatil a fingir
cat > prefs.xml <<'X'
<?xml version='1.0' encoding='utf-8' standalone='yes' ?>
<map><string name="baseUrl">http://10.0.2.2:8099</string><string name="apiKey">x</string><string name="defaultModel">qwen4-q4</string><boolean name="syncPadrao2" value="true"/><boolean name="syncOpenWebUI" value="false"/><boolean name="followups" value="false"/><boolean name="autoTitles" value="false"/></map>
X
D=/data/data/$P/shared_prefs; adb push prefs.xml /data/local/tmp/p.xml; adb shell "U=\$(stat -c %u /data/data/$P); ls $D; cp /data/local/tmp/p.xml $D/definicoes.xml; chown \$U:\$U $D/definicoes.xml; chmod 660 $D/definicoes.xml; restorecon -R $D"
adb shell am start -W -n $P/.MainActivity --es android.intent.extra.TEXT "ola" -a android.intent.action.SEND -t text/plain
sleep 12
python3 app/enviar-no-android.py || mau=1
sleep 6
adb logcat -d > correr.txt
if grep -E "FATAL EXCEPTION|VerifyError" -A12 correr.txt | cut -c1-400 | head -40 | grep .; then echo "MAU: a app fechou-se"; mau=1; else echo "OK a app abre e envia"; fi
adb exec-out screencap -p > ecra-android.png
exit $mau
