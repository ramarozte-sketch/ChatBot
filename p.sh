P=pt.rui.chatlocal; adb install -r ChatLocal.apk; adb root; sleep 4; adb wait-for-device
A=$(adb shell pm path $P | head -1 | cut -d: -f2 | tr -d '\r'); adb shell ls /apex/com.android.art/bin | tr '\n' ' '; adb logcat -c
adb shell "/apex/com.android.art/bin/dex2oat64 --dex-file=$A --oat-file=/data/local/tmp/x.oat --instruction-set=x86_64 --compiler-filter=verify --runtime-arg -verbose:verifier --runtime-arg -Xuse-stderr-logger -j4; echo saida \$?" > d.txt 2>&1
wc d.txt; tail -3 d.txt | cut -c1-300; grep -i "ChatViewModel" d.txt | cut -c1-500 | head; grep -i -E "error|fail|reject" d.txt | cut -c1-300 | head -20; echo ---; adb logcat -d | grep -i dex2oat | cut -c1-300 | tail -15
adb shell "cat /data/local/tmp/x.vdex | wc -c"; adb shell cmd package compile -m verify -f $P; adb logcat -d | grep -E "$P|Verif" | cut -c1-300 | tail -20
