" تلوين صياغة رُمح RUMH لـ Vim/Neovim — مولّد آلياً، لا تحرّره يدوياً.
" المصدر: editors/generate.py من قواعد native/rumh.py
if exists("b:current_syntax")
  finish
endif

syn match rumhName /[^\s.،:؛؟!(){}\[\]«»\-+*/=<>]\+/
syn match rumhPunct /[.،:؛؟!(){}\[\]«»\-+*/=<>]/
syn match rumhNumber /[0-9٠-٩]\+\(\.[0-9٠-٩]\+\)\?/
syn match rumhConnect /\%(^\|[\s.،:؛؟!(){}\[\]«»\-+*/=<>]\)\zs\%(الأكثر\|أخيراً\|بقيمة\|الأقل\|مضروب\|مقسوم\|يساوي\|مختلف\|يحتوي\|أولاً\|باسم\|لأجل\|زائد\|ناقص\|أكبر\|أصغر\|فضلك\|على\|عند\|إلا\|لكن\|بين\|بعد\|ذلك\|في\|من\|عن\|ثم\|أو\|هي\|هو\|بل\|لي\|و\)\ze\%($\|[\s.،:؛؟!(){}\[\]«»\-+*/=<>]\)/
syn match rumhVerb /\%(^\|[\s.،:؛؟!(){}\[\]«»\-+*/=<>]\)\zs\%(استدعِ\|استبدل\|استخرج\|استدع\|انتظر\|اطبع\|اجعل\|احذف\|اسأل\|اعكس\|احفظ\|خزّن\|اقرأ\|اكتب\|أرسل\|اجلب\|حلّل\|حوّل\|قسّم\|اجمع\|أنشئ\|أنهِ\|أخطئ\|عرّف\|أضف\|ناد\|نقص\|رتب\|أعط\|ضع\|زد\|قم\)\ze\%($\|[\s.،:؛؟!(){}\[\]«»\-+*/=<>]\)/
syn match rumhKeyword /\%(^\|[\s.،:؛؟!(){}\[\]«»\-+*/=<>]\)\zs\%(الكمبيوتر\|استورد\|استعمل\|وشكراً\|ملاحظة\|طالما\|نهاية\|عندما\|مكتبة\|لولا\|دالة\|فإذن\|وإلا\|حاول\|وإذا\|طابق\|أرجع\|اخرج\|تابع\|أريد\|إذا\|لكل\|دام\|كرر\|صنف\|إذن\|وقع\|ملف\|إلى\|إن\|لو\|كل\|ما\|أن\)\ze\%($\|[\s.،:؛؟!(){}\[\]«»\-+*/=<>]\)/
syn match rumhConstant /\%(^\|[\s.،:؛؟!(){}\[\]«»\-+*/=<>]\)\zs\%(لاشيء\|صحيح\|خطأ\)\ze\%($\|[\s.،:؛؟!(){}\[\]«»\-+*/=<>]\)/
syn match rumhTemplate /{[^{}]*}/ contained
syn region rumhString start=/«/ end=/»/ contains=rumhTemplate
syn match rumhComment /ملاحظة:.*$/

hi def rumhKeyword guifg=#c792ea ctermfg=5
hi def rumhConstant guifg=#c792ea ctermfg=5
hi def rumhVerb guifg=#82aaff ctermfg=4
hi def rumhConnect guifg=#f07178 ctermfg=1
hi def rumhName guifg=#7fdbca ctermfg=6
hi def rumhNumber guifg=#ffcb6b ctermfg=3
hi def rumhString guifg=#c3e88d ctermfg=2
hi def rumhTemplate guifg=#ffeb95 ctermfg=11
hi def rumhPunct guifg=#546e7a ctermfg=8
hi def rumhComment guifg=#546e7a ctermfg=8 gui=italic cterm=italic

let b:current_syntax = "rumh"
