set -x
adb shell settings put global hide_error_dialogs 1; sleep 45
python3 -c "import PIL" || pip install pillow --break-system-packages
python3 medir/servidor.py &
sleep 12
curl -sL -o antiga.apk https://github.com/ramarozte-sketch/ChatBot/releases/download/v444/ChatLocal.apk
adb install -r antiga.apk && FOTOS=1 python3 medir/medir.py antiga
sleep 15
adb install -r ChatLocal.apk && FOTOS=1 python3 medir/medir.py nova
adb install -r -d antiga.apk && python3 medir/medir.py antiga2
kill %1; true
