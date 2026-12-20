# دفتر الرسائل — تطبيق ويب برُمح

خادم ويب عربي بأسلوب الرسالة، يخزّن الرسائل في التخزين الدائم.

```sh
rumh build دفتر_رسائل.rumh -o دفتر
./دفتر
# افتح http://localhost:8765
curl -X POST --data 'أول رسالة' http://localhost:8765/أضف
curl http://localhost:8765/رسائل
```
