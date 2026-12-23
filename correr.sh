P=com.rui.arma3d
for x in a b; do
  adb uninstall $P; adb install $x.apk; adb logcat -c
  adb shell am start -n $P/.MainActivity; sleep 15
  adb exec-out screencap -p > $x-1.png
  echo "== $x processo: $(adb shell pidof $P)"; adb logcat -d > log-$x.txt; grep -A6 "FATAL EXCEPTION" log-$x.txt | head -12
  if [ $x = b ]; then
    adb shell wm size; S=$(adb shell dumpsys window displays | grep -o "cur=[0-9x]*" | head -1); echo $S; W=${S#cur=}; H=${W#*x}; W=${W%x*}
    adb shell input tap $((W/2)) $((H*62/100)); sleep 12; adb exec-out screencap -p > b-2.png
    adb logcat -d > log-b.txt; grep -i "chromium.*console\|FATAL" log-b.txt | tail -8
  fi
done
exit 0
