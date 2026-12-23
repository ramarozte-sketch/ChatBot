set -x
python3 medir/servidor.py & 
curl -sL -o antiga.apk https://github.com/ramarozte-sketch/ChatBot/releases/download/v438/ChatLocal.apk
adb install -r antiga.apk && python3 medir/medir.py antiga
adb install -r ChatLocal.apk && FOTOS=1 python3 medir/medir.py nova
ls -la antiga.apk ChatLocal.apk
kill %1; true
