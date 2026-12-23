set -x
adb shell settings put global hide_error_dialogs 1; sleep 45; adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS
python3 medir/servidor.py & 
curl -sL -o antiga.apk https://github.com/ramarozte-sketch/ChatBot/releases/download/v438/ChatLocal.apk
adb install -r antiga.apk && python3 medir/medir.py antiga
adb install -r ChatLocal.apk && FOTOS=1 python3 medir/medir.py nova
adb uninstall pt.rui.chatlocal; adb install antiga.apk && python3 medir/medir.py antiga
ls -la antiga.apk ChatLocal.apk
kill %1; true
