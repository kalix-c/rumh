# صورة رُمح RUMH — لغة برمجة عربية أصلية
#
# البناء:    docker build -t rumh .
# الإصدار:   docker run --rm rumh version
# برنامجك:   docker run --rm -v "$PWD:/work" rumh run سلام.rumh
# بناء أصلي: docker run --rm -v "$PWD:/work" rumh build سلام.rumh
# وضع تفاعلي: docker run --rm -it rumh repl
#
# ملاحظة: أمر «rumh package install» من روابط git يحتاج git،
# وهو غير مثبّت في هذه الصورة الخفيفة عمداً.

FROM debian:bookworm-slim

# python3: لبناء مترجم رُمح الذاتي أول مرة ولتشغيل أمر rumh نفسه.
# gcc: يوفّر cc لترجمة برامج رُمح إلى ملفات تنفيذية أصلية.
# البرامج المنتجة بعد البناء أصلية ولا تحتاج Python وقت تشغيلها.
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/*

# ترميز UTF-8 صريح حتى تخرج العربية سليمة في أي طرفية.
# RUMH_CACHE: مكان ثابت داخل الصورة لذاكرة المترجم الذاتي،
# حتى يُبنى مرة واحدة وقت بناء الصورة لا عند كل تشغيل.
ENV LANG=C.UTF-8 \
    PYTHONUTF8=1 \
    RUMH_CACHE=/opt/rumh-cache

WORKDIR /opt/rumh-src
COPY . .

# التثبيت بـsh لأن وضع تنفيذ install.sh في Git ‏100644.
# ثم «تسخين» الذاكرة بتشغيل أول برنامج والتحقق من ناتجه،
# فيفشل بناء الصورة إن لم تعمل رُمح فعلاً داخلها.
RUN sh native/install.sh --prefix /usr/local \
 && mkdir -p /opt/rumh-cache /work \
 && printf '%s\n' \
      'إلى الكمبيوتر.' \
      'أضف متغير باسم المجموع.' \
      'أضف متغير باسم النقط.' \
      'النقط هي: 14-9-17.' \
      'أريد أن تحسب لي مجموع النقط، وتحفظه في المجموع.' \
      'ثم اطبع «المجموع هو {المجموع}».' \
      'وشكراً.' > /tmp/سلام.rumh \
 && rumh run /tmp/سلام.rumh | grep -q 'المجموع هو 40' \
 && chmod -R a+rwX /opt/rumh-cache \
 && rm -rf /opt/rumh-src /tmp/سلام.rumh

# مجلد عملك يُركَّب هنا عادة: -v "$PWD:/work"
WORKDIR /work

ENTRYPOINT ["rumh"]
CMD ["version"]
