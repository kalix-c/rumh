# تغليف وتوزيع رُمح RUMH

هذه المجلدات تجهّز رُمح 2.14.0 للتوزيع بطرق مختلفة.
لا شيء منها منشور بعد؛ كل طريقة تحتاج خطوة أخيرة بحساب
صاحب المشروع، موضّحة تحت كل قسم.

الحدود الصادقة نفسها في كل الطرق: **Linux هي المنصة
المختبرة**، macOS غير مختبرة فعلياً، ودعم Windows جاهز للتجربة بحدود موثقة، لم يُختبر على Windows حقيقي بعد.
المتطلبات وقت التشغيل: Python 3 (لبناء المترجم الذاتي أول
مرة ولتشغيل أمر `rumh`) ومترجم C ‏(`cc`) لترجمة البرامج؛
البرامج المنتجة أصلية وتعمل بلا Python.

## Docker

الملفات: `Dockerfile` و`.dockerignore` في جذر المستودع.

```sh
docker build -t rumh .
docker run --rm rumh version
docker run --rm -v "$PWD:/work" rumh run سلام.rumh
docker run --rm -v "$PWD:/work" rumh build سلام.rumh
docker run --rm -it rumh repl
```

الصورة مبنية على `debian:bookworm-slim` وفيها `python3`
و`gcc` فقط. مترجم رُمح الذاتي يُبنى ويُتحقق منه وقت بناء
الصورة (بتشغيل أول برنامج وفحص ناتجه «المجموع هو 40»)،
فلا ينتظر المستخدم البناء الأول عند كل تشغيل.

حدّ معروف: أمر `rumh package install` من روابط git يحتاج
`git`، وهو غير مثبّت في الصورة الخفيفة عمداً.

**النشر يحتاج حساباً:** دفع الصورة إلى سجل صور عام يتطلب
حساباً واعتماداً لا يملكه إلا صاحب المشروع، مثلاً:

- Docker Hub: حساب على hub.docker.com ثم
  `docker login` و`docker push <اسم-الحساب>/rumh:2.14.0`.
- GitHub Container Registry ‏(GHCR): يستعمل حساب GitHub
  نفسه وصلاحية `write:packages`، والصورة تصبح
  `ghcr.io/kalix-c/rumh:2.14.0`.

حتى يتم ذلك، يبني كل مستخدم الصورة محلياً من المستودع
كما في الأوامر أعلاه.

## Arch Linux ‏(AUR)

الملفات: `packaging/aur/PKGBUILD` و`packaging/aur/.SRCINFO`.

الحزمة تجلب أرشيف الإصدار `rumh-2.14.0.tar.gz` من
GitHub Releases (وسم `v2.14.0`) وتثبّته في `/usr`.
قبل رفعها إلى AUR يلزم:

1. إنشاء إصدار GitHub بوسم `v2.14.0` ورفع الأرشيف
   المبني بـ`make -C native release` إليه. إن أُعيد بناء
   الأرشيف تغيّرت بصمته، فحدّث `sha256sums` في
   `PKGBUILD` و`.SRCINFO` معاً.
2. حساب AUR ومفتاح SSH مسجّل فيه، ثم دفع الملفين إلى
   مستودع `rumh` على aur.archlinux.org.

بعد النشر يثبّتها المستخدم بـ`yay -S rumh` أو ما يشبهه.

## Nix

الملفات: `packaging/nix/flake.nix` و`packaging/nix/default.nix`.
يبنيان رُمح من مصدر المستودع مباشرة، مع `python3` و`cc`
مضمّنين في غلاف الأمر وقت التشغيل.

```sh
nix build ./packaging/nix
./result/bin/rumh version
nix run ./packaging/nix -- run سلام.rumh
```

لا نشر مركزياً هنا: يكفي أن يكون المستودع عاماً ليستعمل
أي مستخدم Nix الـflake من رابطه. الإدراج في nixpkgs
الرسمي خطوة لاحقة تحتاج طلب سحب ومراجعة من مشرفي nixpkgs.
تنبيه صدق: ملفا Nix رُوجعا يدوياً ولم يُبنيا بـNix فعلي بعد.

## منصات وقوائم أخرى

نصوص إدراج جاهزة (وصف عربي وإنجليزي، حدود صادقة، وقائمة
منصات بما يحتاجه كل إدراج) في
[`docs/إدراج_المنصات.md`](../docs/إدراج_المنصات.md).
