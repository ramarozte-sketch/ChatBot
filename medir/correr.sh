set -x
adb shell settings put global hide_error_dialogs 1; sleep 45
python3 medir/servidor.py &
curl -sL -o antiga.apk https://github.com/ramarozte-sketch/ChatBot/releases/download/v457/ChatLocal.apk
adb install -r antiga.apk && FOTOS=1 python3 medir/medir.py antiga
sleep 5
adb install -r ChatLocal.apk && FOTOS=1 python3 medir/medir.py nova
kill %1; true
