# رُمح RUMH — أمر واحد
PREFIX ?= /usr/local
VERSION := 2.14.0
DIST ?= dist

.PHONY: test install release
test:
	python3 -m unittest test_native -v

install:
	sh ./install.sh --prefix $(PREFIX)

# حزمة إصدار: rumh-$(VERSION).tar.gz فيها install.sh والمكتبة
# القياسية والاستضافة الذاتية والأمثلة والدروس
release:
	rm -rf $(DIST)/rumh-$(VERSION)
	mkdir -p $(DIST)/rumh-$(VERSION)/lib/rumh $(DIST)/rumh-$(VERSION)/docs
	cp install.sh $(DIST)/rumh-$(VERSION)/
	cp ../README.md ../LICENSE $(DIST)/rumh-$(VERSION)/
	cp ../docs/دروس.md ../docs/أداء.md ../docs/مرجع.md ../docs/سجل_التغييرات.md ../docs/رسالة.md ../docs/أسلوب.md ../docs/تثبيت_الصياغة.md ../docs/للمبتدئ.md ../docs/خطة.md ../docs/إثبات.md $(DIST)/rumh-$(VERSION)/docs/
	cp rumh.py rumhc.py rumh_runtime.h README.md \
	   $(DIST)/rumh-$(VERSION)/lib/rumh/
	cp ../converter/rumh_interpreter.py $(DIST)/rumh-$(VERSION)/lib/rumh/
	cp -r stdlib selfhost examples اختبارات bench ../examples \
	   $(DIST)/rumh-$(VERSION)/lib/rumh/
	cp -r ../converter/examples \
	   $(DIST)/rumh-$(VERSION)/lib/rumh/converter-examples
	find $(DIST)/rumh-$(VERSION) -name __pycache__ -type d -prune \
	   -exec rm -rf {} + 2>/dev/null || true
	find $(DIST)/rumh-$(VERSION) \( -name '*.db' -o -name '*.kv' \) -delete
	chmod +x $(DIST)/rumh-$(VERSION)/install.sh
	tar --owner=0 --group=0 --numeric-owner -czf $(DIST)/rumh-$(VERSION).tar.gz -C $(DIST) rumh-$(VERSION)
	@echo "تم: $(DIST)/rumh-$(VERSION).tar.gz"
