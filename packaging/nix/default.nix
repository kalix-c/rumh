# حزمة رُمح RUMH لـNix — تبني من مصدر المستودع مباشرة.
#
# الاستعمال من جذر المستودع:
#   nix-build packaging/nix/default.nix
# أو عبر flake.nix المجاور (انظر packaging/README.md).
#
# ملاحظة: لم تُختبر هذه الحزمة بتشغيل Nix فعلي بعد؛
# رُوجعت صياغتها يدوياً فقط. أول من يجرّبها على NixOS
# فليتحقق من «rumh version» وتشغيل سلام.rumh.

{ lib
, stdenv
, python3
, makeWrapper
  # مصدر المستودع: افتراضياً جذر هذا المستودع نسبة لهذا الملف،
  # ويمرّره flake.nix صراحة عند البناء من flake.
, src ? ../..
}:

stdenv.mkDerivation {
  pname = "rumh";
  version = "2.14.0";

  inherit src;

  # لا مرحلة بناء: رُمح تُثبَّت من المصدر، ومترجمها الذاتي
  # يُبنى أول تشغيل ويُخزَّن في ~/.cache/rumh عند المستخدم.
  dontBuild = true;

  nativeBuildInputs = [ makeWrapper ];

  installPhase = ''
    runHook preInstall

    # install.sh يثبّت bin/rumh وlib/rumh تحت البادئة،
    # والغلاف يجد مكتبته نسبة لموقعه. نستدعيه بـsh لأن
    # وضع تنفيذه في Git ‏100644.
    sh native/install.sh --prefix "$out"

    # أمر rumh يحتاج وقت التشغيل: python3 لتشغيله وبناء
    # المترجم الذاتي أول مرة، وcc لترجمة البرامج إلى أصلية.
    # نضعهما في PATH الغلاف حتى يعمل بلا تثبيت إضافي.
    wrapProgram "$out/bin/rumh" \
      --prefix PATH : ${lib.makeBinPath [ python3 stdenv.cc ]}

    install -Dm644 LICENSE "$out/share/licenses/rumh/LICENSE"
    mkdir -p "$out/share/doc/rumh"
    cp README.md "$out/share/doc/rumh/"
    cp -r docs "$out/share/doc/rumh/"

    runHook postInstall
  '';

  meta = with lib; {
    description = "Arabic programming language: write code as Arabic sentences, compile to native binaries";
    homepage = "https://github.com/kalix-c/rumh";
    license = licenses.mit;
    # Linux هي المنصة المختبرة؛ macOS غير مختبرة فعلياً،
    # وWindows غير مدعومة، فلا ندّعي غير Linux هنا.
    platforms = platforms.linux;
    mainProgram = "rumh";
  };
}
