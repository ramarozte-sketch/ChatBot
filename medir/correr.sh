set -x
adb shell settings put global hide_error_dialogs 1; sleep 40
python3 -c "import PIL" || pip install pillow --break-system-packages
python3 medir/servidor.py &
sleep 20
curl -sL -o antiga.apk https://github.com/ramarozte-sketch/ChatBot/releases/download/v461/ChatLocal.apk
adb install -r antiga.apk && python3 medir/medir.py antiga
adb install -r ChatLocal.apk
adb shell am force-stop pt.rui.chatlocal; adb shell am start -W -n pt.rui.chatlocal/.MainActivity; sleep 45; adb exec-out screencap -p > /tmp/x.png; adb shell dumpsys meminfo pt.rui.chatlocal | grep -E "TOTAL PSS|Dalvik Heap" | sed 's/^/MEDIDA migrada /'; adb shell du -sh /data/data/pt.rui.chatlocal/files/chats /data/data/pt.rui.chatlocal/files/midia | sed 's/^/MEDIDA migrada /'; adb shell grep -a "conversas" /data/data/pt.rui.chatlocal/no_backup/registo/app.log | tail -2 | sed 's/^/MEDIDA migrada /'
FOTOS=1 python3 medir/medir.py nova
kill %1; true
