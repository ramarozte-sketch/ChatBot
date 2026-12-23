set -x
adb shell settings put global hide_error_dialogs 1; sleep 45
python3 -c "import PIL" || pip install pillow --break-system-packages
python3 medir/servidor.py &
sleep 12
sleep 15
adb install -r ChatLocal.apk && FOTOS=1 python3 medir/medir.py nova
kill %1; true
