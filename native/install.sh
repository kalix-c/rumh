#!/bin/sh
# مثبّت رُمح RUMH 1.2.0 — يثبّت أمر rumh ومكتبته القياسية
# والاستضافة الذاتية تحت PREFIX (افتراضياً /usr/local).
# الاستعمال: ./install.sh [--prefix /مسار/التثبيت]
set -eu
PREFIX=/usr/local
while [ $# -gt 0 ]; do
    case "$1" in
        --prefix) PREFIX=$2; shift 2 ;;
        --prefix=*) PREFIX=${1#--prefix=}; shift ;;
        -h|--help)
            echo "الاستعمال: ./install.sh [--prefix /مسار/التثبيت]"
            exit 0 ;;
        *) echo "خيار غير معروف: $1" >&2; exit 2 ;;
    esac
done
SRC=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$PREFIX/lib/rumh" "$PREFIX/bin"
if [ -d "$SRC/lib/rumh" ]; then
    # داخل حزمة الإصدار المستخرجة
    cp -R "$SRC/lib/rumh/." "$PREFIX/lib/rumh/"
elif [ -f "$SRC/rumh.py" ]; then
    # داخل مستودع التطوير (native/)
    cp "$SRC/rumh.py" "$SRC/rumhc.py" "$SRC/rumh_runtime.h" \
       "$PREFIX/lib/rumh/"
    cp -R "$SRC/stdlib" "$SRC/selfhost" "$SRC/examples" \
          "$SRC/اختبارات" "$PREFIX/lib/rumh/"
    cp "$SRC/../converter/rumh_interpreter.py" "$PREFIX/lib/rumh/"
else
    echo "ما لقيتش ملفات رُمح جنب install.sh" >&2
    exit 1
fi
find "$PREFIX/lib/rumh" -name __pycache__ -type d -prune \
     -exec rm -rf {} + 2>/dev/null || true
# غلاف قابل للنقل: يجد مكتبته نسبة لموقعه، فلا ينكسر بنقل PREFIX
cat > "$PREFIX/bin/rumh" <<'WRAPPER'
#!/bin/sh
exec python3 "$(dirname -- "$0")/../lib/rumh/rumh.py" "$@"
WRAPPER
chmod +x "$PREFIX/bin/rumh"
echo "تم تثبيت رُمح RUMH في $PREFIX"
echo "جرّب: $PREFIX/bin/rumh version"
