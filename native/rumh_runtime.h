/* RUMH native runtime — C, no Python at runtime. */
#define _GNU_SOURCE
#ifndef RUMH_RUNTIME_H
#define RUMH_RUNTIME_H
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <unistd.h>
#include <setjmp.h>
#include <stdarg.h>
#include <ctype.h>
#include <dlfcn.h>
#include <errno.h>
#include <netdb.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <signal.h>
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/resource.h>
#include <dirent.h>
#include <sys/wait.h>
#include <stdint.h>
#include <regex.h>
#include <locale.h>

/* جمع قمامة: Boehm GC تُفتح وقت التشغيل بـdlopen إن وُجدت (libgc.so.1)،
   فتُحرَّر القيم غير المستعملة في البرامج الطويلة والبوتات؛ بلا libgc
   يرجع التخصيص العادي. RUMH_NO_GC يعطّلها. */
static void* (*p_gc_malloc)(size_t);
static void* (*p_gc_malloc_atomic)(size_t);
static void* (*p_gc_realloc)(void*,size_t);
static void (*p_gc_free)(void*);
static void* (*p_gc_base)(void*);
static int gc_state; /*0 لم تُفحص 1 خدامة 2 معطلة*/
/* ملف تنفيذي ثابت (-static) ينهار إن فتح libgc بـdlopen (Boehm لا
   يجد مقطع بياناته)؛ نكتشفه بغياب PT_INTERP في ترويسة ELF ونتخطى
   جمع القمامة فيه — التخصيص العادي يخدم. */
static int is_static_executable(void){
    FILE* f=fopen("/proc/self/exe","rb");
    if(!f) return 0;
    unsigned char eh[64];
    size_t got=fread(eh,1,sizeof eh,f);
    if(got<52||eh[0]!=0x7f||eh[1]!='E'||eh[2]!='L'||eh[3]!='F'){
        fclose(f); return 0; }
    int is64=eh[4]==2;
    unsigned long long phoff; unsigned phentsize,phnum;
    if(is64){ memcpy(&phoff,eh+32,8);
        memcpy(&phentsize,eh+54,2); memcpy(&phnum,eh+56,2); }
    else { unsigned int p32; memcpy(&p32,eh+28,4); phoff=p32;
        memcpy(&phentsize,eh+42,2); memcpy(&phnum,eh+44,2); }
    int has_interp=0;
    for(unsigned i=0;i<phnum;i++){
        unsigned type=0;
        if(fseek(f,(long)(phoff+(unsigned long long)i*phentsize),
                 SEEK_SET)!=0) break;
        if(fread(&type,4,1,f)!=1) break;
        if(type==3){ has_interp=1; break; } /* PT_INTERP */
    }
    fclose(f);
    return !has_interp;
}
static void gc_init_once(void){
    if(gc_state) return; gc_state=2;
    if(getenv("RUMH_NO_GC")) return;
    if(is_static_executable()) return;
    void* h=dlopen("libgc.so.1",RTLD_NOW);
    if(!h) return;
    p_gc_malloc=(void*(*)(size_t))dlsym(h,"GC_malloc");
    p_gc_malloc_atomic=(void*(*)(size_t))dlsym(h,"GC_malloc_atomic");
    p_gc_realloc=(void*(*)(void*,size_t))dlsym(h,"GC_realloc");
    p_gc_free=(void(*)(void*))dlsym(h,"GC_free");
    p_gc_base=(void*(*)(void*))dlsym(h,"GC_base");
    void (*gc_init)(void)=(void(*)(void))dlsym(h,"GC_init");
    if(!p_gc_malloc||!p_gc_realloc||!p_gc_free||!p_gc_base||!gc_init) return;
    gc_init(); gc_state=1;
}
static void* rumh_malloc(size_t n){ gc_init_once(); return gc_state==1?p_gc_malloc(n):malloc(n); }
/* نصوص بلا مؤشرات: تخصيص ذري فلا يمسحها جمع القمامة بحثاً عن مؤشرات */
static void* rumh_malloc_atomic(size_t n){ gc_init_once();
    return (gc_state==1&&p_gc_malloc_atomic)?p_gc_malloc_atomic(n):malloc(n); }
static void* rumh_calloc(size_t a,size_t b){ void* p=rumh_malloc(a*b); if(p)memset(p,0,a*b); return p; }
static void* rumh_realloc(void* p,size_t n){
    gc_init_once();
    if(gc_state==1){ if(!p) return p_gc_malloc(n); if(p_gc_base(p)) return p_gc_realloc(p,n); }
    return realloc(p,n);
}
static void rumh_free(void* p){
    if(!p) return; gc_init_once();
    if(gc_state==1&&p_gc_base(p)){ p_gc_free(p); return; }
    free(p);
}
#define malloc rumh_malloc
#define calloc rumh_calloc
#define realloc rumh_realloc
#define free rumh_free

typedef struct Value Value;
typedef struct Env Env;
typedef struct RumhClass RumhClass;
typedef Value (*RumhFn)(Env*, Value*, int, int);

typedef struct { Value* items; int len, cap; } List;
/* حبل نصي (rope): وصل النصوص يبني عقدة تشير للطرفين بدل نسخ النص
   كاملاً، فبناء نص طويل بالوصل المتكرر خطي لا تربيعي. التسطيح
   (flatten) يحدث مرة واحدة عند أول حاجة لنص C ويُخزَّن في العقدة.
   lk/rk: 0 ورقة char* و1 عقدة Rope*. */
typedef struct Task Task;
typedef struct Gen Gen;
typedef struct Rope { void* l; void* r; char* flat;
                      long bytes; long cp; long base; int depth;
                      unsigned char lk, rk; } Rope;
typedef struct { char** keys; Value* vals; int len, cap; } Map;

struct Value {
    int type; /*0 nil 1 bool 2 int 3 double 4 string 5 list 6 card 7 object 8 class 9 function 10 undef 11 rope 12 task 13 generator*/
    union { long long i; double d; char* s; List* list; Map* map;
            Rope* rope; Task* task; Gen* gen; };
    RumhClass* klass;
    RumhFn fn; Env* closure; int nparams; int is_gen;
};
/* مهمة متوازية: عملية فرعية (fork) تنفذ دالة وترجع نتيجتها عبر أنبوب */
struct Task { long pid; int fd; int done; int has_result;
                      Value result; char* err; };
/* مولد كسول: عملية فرعية (fork) تنفذ جسم الدالة المولدة وتتوقف عند
   كل «أعط» منتظرة طلب «التالي» عبر أنبوبين؛ الجسم لا يبدأ أصلاً قبل
   أول طلب، فمولد لا نهائي يخدم ما دمت تأخذ منه قيماً محدودة.
   القيم تُمرَّر JSON كما في المهام (أعداد/نصوص/قوائم/بطاقات). */
struct Gen { long pid; int rfd; int wfd; int done; };
/* بيئة: أول اسمين داخل البنية نفسها (الوسائط والمحليات القليلة هي
   الحالة الشائعة في نداءات الدوال) فلا تخصيصات إضافية لكل نداء؛
   ما زاد يذهب لخريطة فائض تُخصَّص عند الحاجة فقط. */
#define ENV_INLINE 2
struct Env { Env* parent; int nvars; char* ikeys[ENV_INLINE];
             Value ivals[ENV_INLINE]; Map* overflow; };
struct RumhClass {
    char* name; RumhClass* parent;
    char** fields; int nfields;
    char** mnames; RumhFn* mfns; int* mparams; int* mgens;
    Env** mclosures; int nmethods;
};
typedef struct { char* name; RumhFn fn; int nparams; Env* closure; int is_gen; } FnEntry;

static Env* global_env;
static FnEntry* fn_registry; static int fn_count, fn_cap;
static RumhClass** class_registry; static int class_count, class_cap;
static jmp_buf* try_stack[256]; static int try_depth;

static char* xstrdup(const char* s){ size_t n=strlen(s)+1; char* p=rumh_malloc_atomic(n); memcpy(p,s,n); return p; }
static Value v_nil(void){ Value v={0}; v.type=0; return v; }
static Value v_bool(int b){ Value v={0}; v.type=1; v.i=!!b; return v; }
static Value v_int(long long i){ Value v={0}; v.type=2; v.i=i; return v; }
static Value v_double(double d){ Value v={0}; v.type=3; v.d=d; return v; }
static Value v_str(const char* s){ Value v={0}; v.type=4; v.s=xstrdup(s?s:""); return v; }
static Value v_str_own(char* s){ Value v={0}; v.type=4; v.s=s; return v; }
/* قيمة «غير معرّفة بعد» لمحليات المؤشرات في المترجم: قراءتها ترجع
   لبحث البيئة (الخارجي أو خطأ عربي) كما قبل التحسين تماماً. */
static Value v_undef(void){ Value v={0}; v.type=10; return v; }
static int utf8_len(const char* s);
static int is_str(Value v){ return v.type==4||v.type==11; }
static long str_bytes(Value v){
    return v.type==11?v.rope->bytes:(long)strlen(v.s); }
static const char* rope_flatten(Rope* r){
    if(r->flat) return r->flat;
    char* out=rumh_malloc_atomic(r->bytes+1); long pos=0;
    typedef struct { void* p; int kind; } RItem;
    int cap=64,n=0; RItem* st=malloc(cap*sizeof(RItem));
    st[n++]=(RItem){r,1};
    while(n){ RItem it=st[--n];
        if(it.kind==0){ long l=(long)strlen((char*)it.p);
            memcpy(out+pos,it.p,l); pos+=l; }
        else { Rope* node=(Rope*)it.p;
            if(node->flat){ memcpy(out+pos,node->flat,node->bytes);
                pos+=node->bytes; }
            else { if(n+2>cap){ cap*=2; st=realloc(st,cap*sizeof(RItem)); }
                st[n++]=(RItem){node->r,node->rk};
                st[n++]=(RItem){node->l,node->lk}; } } }
    out[pos]=0; free(st); r->flat=out; return out; }
static const char* str_cstr(Value v){
    return v.type==11?rope_flatten(v.rope):v.s; }
static long str_cp(Value v){
    if(v.type==11){ if(v.rope->cp<0)
            v.rope->cp=utf8_len(rope_flatten(v.rope));
        return v.rope->cp; }
    return utf8_len(v.s); }
static Value v_rope(Value a,Value b){
    if(str_bytes(a)==0) return b;
    if(str_bytes(b)==0) return a;
    Rope* r=malloc(sizeof(Rope)); r->flat=NULL; r->cp=-1;
    r->l=a.type==11?(void*)a.rope:(void*)a.s; r->lk=a.type==11;
    r->r=b.type==11?(void*)b.rope:(void*)b.s; r->rk=b.type==11;
    r->bytes=str_bytes(a)+str_bytes(b);
    int da=a.type==11?a.rope->depth:0, db=b.type==11?b.rope->depth:0;
    r->depth=(da>db?da:db)+1;
    long ba=a.type==11?a.rope->base:str_bytes(a);
    long bb=b.type==11?b.rope->base:str_bytes(b);
    r->base=ba>bb?ba:bb;
    /* سلسلة عميقة جداً تُسطَّح مرة عند تضاعف الحجم: كلفة التسطيح
       الكلية خطية، وعمق السلسلة يبقى محدوداً فلا يخنق جمع القمامة
       بمسح مئات آلاف العقد في كل دورة. */
    if(r->depth>512&&r->bytes>32768&&r->bytes>2*r->base)
        return v_str_own((char*)rope_flatten(r));
    Value v={0}; v.type=11; v.rope=r; return v; }

static char rumh_last_error[1024]; static int rumh_last_error_line;
static void rumh_error(int line, const char* msg){
    snprintf(rumh_last_error,sizeof rumh_last_error,"%s",msg);
    rumh_last_error_line=line;
    if(try_depth>0){ try_depth--; longjmp(*try_stack[try_depth],1); }
    fprintf(stderr,"خطأ في السطر %d: %s\n",line,msg);
    exit(1);
}
static void try_push(jmp_buf* jb){ if(try_depth<256) try_stack[try_depth++]=jb; }
static void try_pop(void){ if(try_depth>0) try_depth--; }
static void try_pop_n(int n){ while(n-->0) try_pop(); }

/* تداخل الأسماء: كل اسم يُحفظ مرة واحدة، فمقارنة الأسماء في البحث
   تصير مقارنة مؤشرات بدل strcmp على النص العربي في كل مرة. */
static char** intern_tab; static int intern_cap, intern_len;
static unsigned name_hash(const char* s){
    unsigned h=2166136261u;
    while(*s){ h^=(unsigned char)*s++; h*=16777619u; }
    return h;
}
static const char* intern_find(const char* s){
    if(!intern_tab) return NULL;
    unsigned mask=(unsigned)intern_cap-1, i=name_hash(s)&mask;
    while(intern_tab[i]){
        if(intern_tab[i]==s||!strcmp(intern_tab[i],s)) return intern_tab[i];
        i=(i+1)&mask;
    }
    return NULL;
}
/* ذاكرة مؤشرات لأسماء حرفية في كود البرنامج المولّد: نفس المؤشر
   الحرفي يرجع دائماً لنفس الاسم المداخل، فنتفادى التجزئة والمقارنة
   في كل بحث. لا تُستعمل إلا لمؤشرات داخل صورة البرنامج التنفيذية
   (نصوص حرفية ثابتة)، لا لنصوص ديناميكية قد يُعاد استعمال عنوانها. */
extern char __executable_start;
static struct { const char* ptr; const char* interned; } intern_ptr_cache[256];
static int name_is_literal(const char* s){
    return s>=(const char*)&__executable_start
        && s<(const char*)&intern_tab;
}
static const char* intern_cached(const char* s,int create);
static const char* intern_name(const char* s){
    const char* found=intern_find(s);
    if(found) return found;
    if(!intern_cap||(intern_len+1)*2>=intern_cap){
        int ncap=intern_cap?intern_cap*2:1024;
        char** ntab=calloc(ncap,sizeof(char*));
        for(int i=0;i<intern_cap;i++) if(intern_tab[i]){
            unsigned mask=(unsigned)ncap-1, j=name_hash(intern_tab[i])&mask;
            while(ntab[j]) j=(j+1)&mask;
            ntab[j]=intern_tab[i];
        }
        free(intern_tab); intern_tab=ntab; intern_cap=ncap;
    }
    char* copy=xstrdup(s);
    unsigned mask=(unsigned)intern_cap-1, i=name_hash(copy)&mask;
    while(intern_tab[i]) i=(i+1)&mask;
    intern_tab[i]=copy; intern_len++;
    return copy;
}
static const char* intern_cached(const char* s,int create){
    if(name_is_literal(s)){
        unsigned slot=(unsigned)(((uintptr_t)s>>4)&255);
        if(intern_ptr_cache[slot].ptr==s)
            return intern_ptr_cache[slot].interned;
        const char* r=create?intern_name(s):intern_find(s);
        if(r){ intern_ptr_cache[slot].ptr=s;
               intern_ptr_cache[slot].interned=r; }
        return r;
    }
    return create?intern_name(s):intern_find(s);
}
static void map_set(Map* m,const char* k,Value v){
    const char* key=intern_cached(k,1);
    for(int i=0;i<m->len;i++) if(m->keys[i]==key){ m->vals[i]=v; return; }
    if(m->len>=m->cap){ m->cap=m->cap?m->cap*2:8;
        m->keys=realloc(m->keys,m->cap*sizeof(char*));
        m->vals=realloc(m->vals,m->cap*sizeof(Value)); }
    m->keys[m->len]=(char*)key; m->vals[m->len]=v; m->len++;
}
static int map_get_key(Map* m,const char* key,Value* out){
    for(int i=0;i<m->len;i++) if(m->keys[i]==key){ *out=m->vals[i]; return 1; }
    return 0;
}
static int map_get(Map* m,const char* k,Value* out){
    const char* key=intern_cached(k,0);
    if(!key) return 0; /* كل مفاتيح الخرائط مداخلة، فغير المداخل غائب */
    return map_get_key(m,key,out);
}
static Env* env_new(Env* parent){ Env* e=malloc(sizeof(Env)); e->parent=parent;
    e->nvars=0; e->overflow=NULL; memset(e->ikeys,0,sizeof e->ikeys); return e; }
/* بحث في بيئة واحدة فقط (بلا آباء)؛ key مداخل */
static int env_lookup_key(Env* e,const char* key,Value* out){
    for(int i=0;i<e->nvars;i++) if(e->ikeys[i]==key){ *out=e->ivals[i]; return 1; }
    if(e->overflow) return map_get_key(e->overflow,key,out);
    return 0;
}
static int env_lookup(Env* e,const char* name,Value* out){
    const char* key=intern_cached(name,0);
    if(!key) return 0;
    return env_lookup_key(e,key,out);
}
static Value env_get(Env* e,const char* name,int line){
    const char* key=intern_cached(name,0);
    if(key) for(Env* c=e;c;c=c->parent){ Value v;
        if(env_lookup_key(c,key,&v)) return v; }
    char buf[512]; snprintf(buf,sizeof buf,"ما عرفتش الاسم «%s». عرّفو بـ«ضع» قبل ما تستعملو.",name);
    rumh_error(line,buf); return v_nil();
}
static Value* env_slot_ptr(Env* e,const char* key){
    for(int i=0;i<e->nvars;i++) if(e->ikeys[i]==key) return &e->ivals[i];
    if(e->overflow) for(int i=0;i<e->overflow->len;i++)
        if(e->overflow->keys[i]==key) return &e->overflow->vals[i];
    return NULL;
}
static void env_define_key(Env* e,const char* key,Value v){
    Value* slot=env_slot_ptr(e,key);
    if(slot){ *slot=v; return; }
    if(e->nvars<ENV_INLINE){ e->ikeys[e->nvars]=(char*)key;
        e->ivals[e->nvars]=v; e->nvars++; return; }
    if(!e->overflow) e->overflow=calloc(1,sizeof(Map));
    map_set(e->overflow,key,v);
}
static void env_define(Env* e,const char* name,Value v){
    env_define_key(e,intern_cached(name,1),v);
}
static void env_set(Env* e,const char* name,Value v){
    const char* key=intern_cached(name,1);
    for(Env* c=e;c;c=c->parent){ Value* slot=env_slot_ptr(c,key);
        if(slot){ *slot=v; return; } }
    env_define_key(e,key,v);
}

static int truthy(Value v){
    switch(v.type){ case 0:return 0; case 1:return v.i; case 2:return v.i!=0;
        case 3:return v.d!=0; case 4:return v.s[0]!=0;
        case 11:return v.rope->bytes>0;
        case 5:return v.list->len>0; case 6:return v.map->len>0; default:return 1; }
}
static int is_num(Value v){ return v.type==2||v.type==3||v.type==1; }
static double as_double(Value v){ return v.type==3?v.d:(double)v.i; }

static void format_value(Value v,char* buf,size_t n,int inner);
static void format_inner(Value v,char* buf,size_t n){
    if(is_str(v)) snprintf(buf,n,"'%s'",str_cstr(v)); else format_value(v,buf,n,1);
}
static void format_value(Value v,char* buf,size_t n,int inner){
    (void)inner;
    switch(v.type){
    case 0: snprintf(buf,n,"لاشيء"); break;
    case 1: snprintf(buf,n,"%s",v.i?"صحيح":"خطأ"); break;
    case 2: snprintf(buf,n,"%lld",v.i); break;
    case 3:
        if(v.d==floor(v.d)&&fabs(v.d)<1e15) snprintf(buf,n,"%.1f",v.d);
        else snprintf(buf,n,"%.10g",v.d);
        break;
    case 4: case 11: snprintf(buf,n,"%s",str_cstr(v)); break;
    case 12: snprintf(buf,n,"مهمة"); break;
    case 13: snprintf(buf,n,"مولد"); break;
    case 5: { size_t o=0; o+=snprintf(buf+o,n-o,"[");
        for(int i=0;i<v.list->len;i++){ char t[1024]; format_inner(v.list->items[i],t,sizeof t);
            o+=snprintf(buf+o,n-o,"%s%s",i?", ":"",t); if(o>=n-2)break; }
        snprintf(buf+o,n-o,"]"); break; }
    case 6: { size_t o=0; o+=snprintf(buf+o,n-o,"{");
        for(int i=0;i<v.map->len;i++){ char t[1024]; format_inner(v.map->vals[i],t,sizeof t);
            o+=snprintf(buf+o,n-o,"%s'%s': %s",i?", ":"",v.map->keys[i],t); if(o>=n-2)break; }
        snprintf(buf+o,n-o,"}"); break; }
    case 7: { size_t o=0; o+=snprintf(buf+o,n-o,"%s(",v.klass->name);
        for(int i=0;i<v.map->len;i++){ char t[1024]; format_inner(v.map->vals[i],t,sizeof t);
            o+=snprintf(buf+o,n-o,"%s%s=%s",i?"، ":"",v.map->keys[i],t); if(o>=n-2)break; }
        snprintf(buf+o,n-o,")"); break; }
    case 8: snprintf(buf,n,"صنف %s",v.klass->name); break;
    case 9: snprintf(buf,n,"دالة %s",v.s?v.s:""); break;
    default: snprintf(buf,n,"لاشيء"); break;
    }
}
static char* value_to_string(Value v){
    if(is_str(v)) return xstrdup(str_cstr(v));
    char buf[8192]; format_value(v,buf,sizeof buf,0); return xstrdup(buf);
}
static void rumh_print(int line,int nargs,...){
    (void)line; va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs;i++){ Value v=va_arg(ap,Value);
        char* s=value_to_string(v); printf("%s%s",i?" ":"",s); free(s); }
    va_end(ap); printf("\n"); fflush(stdout);
}

/* حفظ/استرجاع اسم في البيئة الحالية حول قائمة مولدة: متغيرها
   يُعرَّف محلياً ولا يلوّث ما حولها ولا يمس اسماً خارجياً بنفس الاسم */
static Value rumh_env_save(Env* e,const char* name,int* existed){
    Value v; *existed=env_lookup(e,name,&v); return *existed?v:v_nil(); }
static void rumh_env_restore(Env* e,const char* name,int existed,Value v){
    if(existed){ env_define(e,name,v); return; }
    const char* key=intern_cached(name,0); if(!key) return;
    for(int i=0;i<e->nvars;i++) if(e->ikeys[i]==key){
        for(int j=i;j<e->nvars-1;j++){ e->ikeys[j]=e->ikeys[j+1];
            e->ivals[j]=e->ivals[j+1]; }
        e->nvars--; return; }
    if(e->overflow) for(int i=0;i<e->overflow->len;i++)
        if(e->overflow->keys[i]==key){
            for(int j=i;j<e->overflow->len-1;j++){
                e->overflow->keys[j]=e->overflow->keys[j+1];
                e->overflow->vals[j]=e->overflow->vals[j+1]; }
            e->overflow->len--; return; }
}
/* نسّق: {} بالترتيب، {1} برقم الوسيط (من 1)، {{ و}} قوسان حرفيان.
   قيمة مفقودة أو قوس وحيد خطأ عربي؛ وسائط زائدة تُتجاهل. */
static Value rumh_format(int line,Value fmt,int nargs,...){
    Value args[64]; va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs&&i<64;i++)args[i]=va_arg(ap,Value);
    va_end(ap);
    char* f=value_to_string(fmt);
    size_t cap=strlen(f)+256,len=0; char* out=malloc(cap); out[0]=0;
    int seq=0;
    for(size_t i=0;f[i];i++){
        char piece[8192]; const char* add=NULL; char one[2]={0,0};
        if(f[i]=='{'&&f[i+1]=='{'){ add="{"; i++; }
        else if(f[i]=='}'&&f[i+1]=='}'){ add="}"; i++; }
        else if(f[i]=='{'){
            size_t j=i+1; long idx=-1;
            if(f[j]=='}'){ idx=seq++; }
            else { long n=0; int digits=0;
                while(f[j]>='0'&&f[j]<='9'){ n=n*10+(f[j]-'0'); j++; digits++; }
                if(digits&&f[j]=='}') idx=n-1; }
            if(idx<0||f[j]!='}'){ free(f); free(out);
                rumh_error(line,"قوس في نص التنسيق ما تسدّش: اكتب {} أو {1}، و{{ لقوس حرفي."); }
            if(idx>=nargs){ free(f); free(out);
                rumh_error(line,"وسائط «نسّق» ما كافياش لمواضع {} في النص."); }
            format_value(args[idx],piece,sizeof piece,0); add=piece; i=j;
        }
        else if(f[i]=='}'){ free(f); free(out);
            rumh_error(line,"قوس إغلاق وحيد في نص التنسيق: اكتب }} لقوس حرفي."); }
        else { one[0]=f[i]; add=one; }
        size_t al=strlen(add);
        if(len+al+1>cap){ while(len+al+1>cap)cap*=2; out=realloc(out,cap); }
        memcpy(out+len,add,al); len+=al; out[len]=0;
    }
    free(f); return v_str_own(out);
}
static int values_equal(Value a,Value b){
    if(is_num(a)&&is_num(b)) return as_double(a)==as_double(b);
    if(is_str(a)&&is_str(b))
        return str_bytes(a)==str_bytes(b)&&!strcmp(str_cstr(a),str_cstr(b));
    if(a.type!=b.type) return 0;
    switch(a.type){ case 0:return 1;
    case 5: if(a.list->len!=b.list->len)return 0;
        for(int i=0;i<a.list->len;i++) if(!values_equal(a.list->items[i],b.list->items[i]))return 0;
        return 1;
    case 6: case 7: if(a.map->len!=b.map->len)return 0;
        for(int i=0;i<a.map->len;i++){ Value t;
            if(!map_get(b.map,a.map->keys[i],&t)||!values_equal(a.map->vals[i],t))return 0; }
        return 1;
    default:return a.i==b.i; }
}
static int value_cmp(Value a,Value b,int line){
    if(is_num(a)&&is_num(b)){ double x=as_double(a),y=as_double(b); return x<y?-1:x>y?1:0; }
    if(is_str(a)&&is_str(b)) return strcmp(str_cstr(a),str_cstr(b));
    rumh_error(line,"ما يمكنش تقارن هاد الأنواع."); return 0;
}
static Value rumh_binop(int line,const char* op,Value a,Value b){
    /* مسار سريع: عددان صحيحان وعملية من حرف واحد (الحالة الشائعة) */
    if(a.type==2&&b.type==2&&op[1]==0){
        switch(op[0]){
        case '+': return v_int(a.i+b.i);
        case '-': return v_int(a.i-b.i);
        case '*': return v_int(a.i*b.i);
        case '/': if(b.i==0)rumh_error(line,"ما يمكنش تقسم على صفر.");
                  return v_double((double)a.i/(double)b.i);
        case '%': if(b.i==0)rumh_error(line,"ما يمكنش تقسم على صفر.");
                  return v_int(((a.i%b.i)+b.i)%b.i);
        }
    }
    if(!strcmp(op,"+")&&(is_str(a)||is_str(b))){
        Value x=is_str(a)?a:v_str_own(value_to_string(a));
        Value y=is_str(b)?b:v_str_own(value_to_string(b));
        /* وصلات صغيرة مسطحة تبقى نصاً عادياً بلا عقد حبل */
        if(x.type==4&&y.type==4&&str_bytes(x)+str_bytes(y)<=128){
            char* r=rumh_malloc_atomic(str_bytes(x)+str_bytes(y)+1);
            strcpy(r,x.s); strcat(r,y.s); return v_str_own(r); }
        return v_rope(x,y);
    }
    if(!strcmp(op,"+")&&a.type==5&&b.type==5){
        Value r; r.type=5; r.list=calloc(1,sizeof(List));
        for(int i=0;i<a.list->len;i++){ if(r.list->len>=r.list->cap){r.list->cap=r.list->cap?r.list->cap*2:8;r.list->items=realloc(r.list->items,r.list->cap*sizeof(Value));} r.list->items[r.list->len++]=a.list->items[i]; }
        for(int i=0;i<b.list->len;i++){ if(r.list->len>=r.list->cap){r.list->cap=r.list->cap?r.list->cap*2:8;r.list->items=realloc(r.list->items,r.list->cap*sizeof(Value));} r.list->items[r.list->len++]=b.list->items[i]; }
        return r;
    }
    if(!is_num(a)||!is_num(b)) rumh_error(line,"العملية خاصها أعداد.");
    double x=as_double(a),y=as_double(b);
    int both_int=(a.type!=3&&b.type!=3);
    if(!strcmp(op,"+")) return both_int?v_int(a.i+b.i):v_double(x+y);
    if(!strcmp(op,"-")) return both_int?v_int(a.i-b.i):v_double(x-y);
    if(!strcmp(op,"*")) return both_int?v_int(a.i*b.i):v_double(x*y);
    if(!strcmp(op,"/")){ if(y==0)rumh_error(line,"ما يمكنش تقسم على صفر."); return v_double(x/y); }
    if(!strcmp(op,"%")){ if(y==0)rumh_error(line,"ما يمكنش تقسم على صفر.");
        return both_int?v_int(((a.i%b.i)+b.i)%b.i):v_double(fmod(x,y)); }
    if(!strcmp(op,"**")){ double r=pow(x,y);
        return (both_int&&y>=0&&r==floor(r)&&fabs(r)<9e15)?v_int((long long)r):v_double(r); }
    rumh_error(line,"عملية مجهولة."); return v_nil();
}
static int contains_value(Value container,Value item){
    if(is_str(container)&&is_str(item))
        return strstr(str_cstr(container),str_cstr(item))!=NULL;
    if(container.type==5){ for(int i=0;i<container.list->len;i++)
        if(values_equal(container.list->items[i],item))return 1; return 0; }
    if(container.type==6||container.type==7){ if(!is_str(item))return 0;
        Value t; return map_get(container.map,str_cstr(item),&t); }
    return 0;
}
static Value rumh_compare(int line,const char* op,Value a,Value b){
    if(a.type==2&&b.type==2){
        if(op[0]=='='&&op[1]=='=') return v_bool(a.i==b.i);
        if(op[0]=='!'&&op[1]=='=') return v_bool(a.i!=b.i);
        if(op[0]=='>'&&op[1]==0) return v_bool(a.i>b.i);
        if(op[0]=='<'&&op[1]==0) return v_bool(a.i<b.i);
        if(op[0]=='>'&&op[1]=='=') return v_bool(a.i>=b.i);
        if(op[0]=='<'&&op[1]=='=') return v_bool(a.i<=b.i);
    }
    if(!strcmp(op,"==")) return v_bool(values_equal(a,b));
    if(!strcmp(op,"!=")) return v_bool(!values_equal(a,b));
    if(!strcmp(op,"in")) return v_bool(contains_value(b,a));
    if(!strcmp(op,"not in")) return v_bool(!contains_value(b,a));
    if(!strcmp(op,"contains")) return v_bool(contains_value(a,b));
    int c=value_cmp(a,b,line);
    if(!strcmp(op,">"))return v_bool(c>0);
    if(!strcmp(op,"<"))return v_bool(c<0);
    if(!strcmp(op,">="))return v_bool(c>=0);
    if(!strcmp(op,"<="))return v_bool(c<=0);
    return v_bool(0);
}
static Value rumh_neg(int line,Value a){
    if(!is_num(a))rumh_error(line,"الناقص خاصو عدد.");
    return a.type==3?v_double(-a.d):v_int(-a.i);
}
static int utf8_len(const char* s){ int n=0; for(const unsigned char* p=(const unsigned char*)s;*p;p++) if((*p&0xC0)!=0x80)n++; return n; }
static char* utf8_at(const char* s,int idx){ /*0-based codepoint*/
    const unsigned char* p=(const unsigned char*)s; int i=0;
    while(*p){ const unsigned char* start=p; p++;
        while((*p&0xC0)==0x80)p++;
        if(i==idx){ size_t n=p-start; char* r=malloc(n+1); memcpy(r,start,n); r[n]=0; return r; }
        i++; }
    return NULL;
}
static int rumh_len_int(Value v,int line){
    if(is_str(v))return (int)str_cp(v);
    if(v.type==5)return v.list->len;
    if(v.type==6||v.type==7)return v.map->len;
    rumh_error(line,"هاد القيمة ما عندهاش طول."); return 0;
}
static Value rumh_builtin(int line,const char* name,Value v){
    if(!strcmp(name,"len")) return v_int(rumh_len_int(v,line));
    if(!strcmp(name,"sum")){ if(v.type!=5)rumh_error(line,"مجموع خاصو قائمة.");
        double s=0; int allint=1;
        for(int i=0;i<v.list->len;i++){ if(!is_num(v.list->items[i]))rumh_error(line,"مجموع خاصو أعداد.");
            if(v.list->items[i].type==3)allint=0; s+=as_double(v.list->items[i]); }
        return allint?v_int((long long)s):v_double(s); }
    if(!strcmp(name,"max")||!strcmp(name,"min")){
        if(v.type!=5||v.list->len==0)rumh_error(line,"خاص قائمة ما فارغاش.");
        Value best=v.list->items[0];
        for(int i=1;i<v.list->len;i++){ int c=value_cmp(v.list->items[i],best,line);
            if((!strcmp(name,"max")&&c>0)||(!strcmp(name,"min")&&c<0))best=v.list->items[i]; }
        return best; }
    if(!strcmp(name,"round")){ if(!is_num(v))rumh_error(line,"تقريب خاصو عدد.");
        return v_int((long long)llround(as_double(v))); }
    if(!strcmp(name,"abs")){ if(!is_num(v))rumh_error(line,"مطلق خاصو عدد.");
        return v.type==3?v_double(fabs(v.d)):v_int(v.i<0?-v.i:v.i); }
    rumh_error(line,"دالة مدمجة مجهولة."); return v_nil();
}
static Value rumh_list(int line,int n,...){ (void)line;
    Value v={0}; v.type=5; v.list=calloc(1,sizeof(List));
    va_list ap; va_start(ap,n);
    for(int i=0;i<n;i++){ if(v.list->len>=v.list->cap){v.list->cap=v.list->cap?v.list->cap*2:8;
        v.list->items=realloc(v.list->items,v.list->cap*sizeof(Value));}
        v.list->items[v.list->len++]=va_arg(ap,Value); }
    va_end(ap); return v;
}
static Value rumh_card(int line,int n,...){ (void)line;
    Value v={0}; v.type=6; v.map=calloc(1,sizeof(Map));
    va_list ap; va_start(ap,n);
    for(int i=0;i<n;i++){ const char* k=va_arg(ap,const char*); Value val=va_arg(ap,Value);
        map_set(v.map,k,val); }
    va_end(ap); return v;
}
static Value rumh_index(int line,Value container,Value index){
    if(!is_num(index))rumh_error(line,"رقم العنصر خاصو يكون عدداً.");
    long long idx=(long long)as_double(index);
    if(idx<1)rumh_error(line,"ترقيم العناصر كيبدا من 1.");
    if(container.type==5){ if(idx>container.list->len)rumh_error(line,"العنصر خارج القائمة.");
        return container.list->items[idx-1]; }
    if(is_str(container)){ char* c=utf8_at(str_cstr(container),(int)idx-1);
        if(!c)rumh_error(line,"العنصر خارج النص."); return v_str_own(c); }
    rumh_error(line,"هاد القيمة ما فيهاش عناصر مرقمة."); return v_nil();
}
static Value rumh_iter_item(Value it,int i,int line){
    if(it.type==5)return it.list->items[i];
    if(is_str(it)){ char* c=utf8_at(str_cstr(it),i); return v_str_own(c?c:xstrdup("")); }
    if(it.type==6||it.type==7)return v_str(it.map->keys[i]);
    rumh_error(line,"ما يمكنش تدور على هاد القيمة."); return v_nil();
}
static void list_push(Value* lst,Value item){
    if(lst->list->len>=lst->list->cap){lst->list->cap=lst->list->cap?lst->list->cap*2:8;
        lst->list->items=realloc(lst->list->items,lst->list->cap*sizeof(Value));}
    lst->list->items[lst->list->len++]=item;
}
static void rumh_list_append(Env* e,int line,const char* name,Value item){
    Value v=env_get(e,name,line); if(v.type!=5)rumh_error(line,"أضف خاصها قائمة.");
    list_push(&v,item);
}
static void rumh_list_remove(Env* e,int line,const char* name,Value item){
    Value v=env_get(e,name,line); if(v.type!=5)rumh_error(line,"احذف خاصها قائمة.");
    for(int i=0;i<v.list->len;i++) if(values_equal(v.list->items[i],item)){
        memmove(&v.list->items[i],&v.list->items[i+1],(v.list->len-i-1)*sizeof(Value));
        v.list->len--; return; }
    rumh_error(line,"القيمة ما كايناش في القائمة.");
}
static int cmp_values_qsort(const void* a,const void* b){
    Value x=*(const Value*)a,y=*(const Value*)b;
    if(is_num(x)&&is_num(y)){double d=as_double(x)-as_double(y);return d<0?-1:d>0?1:0;}
    if(is_str(x)&&is_str(y))return strcmp(str_cstr(x),str_cstr(y));
    return 0;
}
static void rumh_list_append_value(int line,Value v,Value item){
    if(v.type!=5)rumh_error(line,"أضف خاصها قائمة."); list_push(&v,item); }
/* ضعه فيها: أضف آخر_قيمة إلى القائمة التي اسمها في آخر_اسم */
static void rumh_append_last(Env* e,int line){
    Value name_v=env_get(e,"آخر_اسم",line);
    if(!is_str(name_v)||!str_cstr(name_v)[0])
        rumh_error(line,"«ضعه فيها» خاصها قائمة عيّنتها قبل بـ«ضع».");
    char* name=value_to_string(name_v);
    Value target=env_get(e,name,line); free(name);
    if(target.type!=5)
        rumh_error(line,"آخر قائمة عيّنتها ما بقاتش قائمة باش نضيف فيها.");
    list_push(&target,env_get(e,"آخر_قيمة",line));
}
static void rumh_list_remove_value(int line,Value v,Value item){
    if(v.type!=5)rumh_error(line,"احذف خاصها قائمة.");
    for(int i=0;i<v.list->len;i++) if(values_equal(v.list->items[i],item)){
        memmove(&v.list->items[i],&v.list->items[i+1],(v.list->len-i-1)*sizeof(Value));
        v.list->len--; return; }
    rumh_error(line,"القيمة ما كايناش في القائمة."); }
static void rumh_list_sort(Env* e,int line,const char* name){
    Value v=env_get(e,name,line); if(v.type!=5)rumh_error(line,"رتب خاصها قائمة.");
    qsort(v.list->items,v.list->len,sizeof(Value),cmp_values_qsort);
}
static void rumh_list_reverse(Env* e,int line,const char* name){
    Value v=env_get(e,name,line); if(v.type!=5)rumh_error(line,"اعكس خاصها قائمة.");
    for(int i=0,j=v.list->len-1;i<j;i++,j--){ Value t=v.list->items[i];
        v.list->items[i]=v.list->items[j]; v.list->items[j]=t; }
}
static void rumh_list_sort_value(int line,Value v){
    if(v.type!=5)rumh_error(line,"رتب خاصها قائمة.");
    qsort(v.list->items,v.list->len,sizeof(Value),cmp_values_qsort); }
static void rumh_list_reverse_value(int line,Value v){
    if(v.type!=5)rumh_error(line,"اعكس خاصها قائمة.");
    for(int i=0,j=v.list->len-1;i<j;i++,j--){ Value t=v.list->items[i];
        v.list->items[i]=v.list->items[j]; v.list->items[j]=t; } }
/* تحويل حالة يونيكود: فك UTF-8، خريطة حالة، إعادة ترميز.
   يغطي ASCII واللاتينية الموسعة واليونانية والسيريلية؛ العربية بلا حالة. */
static unsigned utf8_decode(const unsigned char* p,int* adv){
    if(p[0]<0x80){ *adv=1; return p[0]; }
    if((p[0]&0xE0)==0xC0&&(p[1]&0xC0)==0x80){ *adv=2; return ((p[0]&0x1F)<<6)|(p[1]&0x3F); }
    if((p[0]&0xF0)==0xE0&&(p[1]&0xC0)==0x80&&(p[2]&0xC0)==0x80){ *adv=3;
        return ((p[0]&0x0F)<<12)|((p[1]&0x3F)<<6)|(p[2]&0x3F); }
    if((p[0]&0xF8)==0xF0&&(p[1]&0xC0)==0x80&&(p[2]&0xC0)==0x80&&(p[3]&0xC0)==0x80){ *adv=4;
        return ((p[0]&0x07)<<18)|((p[1]&0x3F)<<12)|((p[2]&0x3F)<<6)|(p[3]&0x3F); }
    *adv=1; return p[0];
}
static int utf8_encode(unsigned cp,char* out){
    if(cp<0x80){ out[0]=(char)cp; return 1; }
    if(cp<0x800){ out[0]=(char)(0xC0|(cp>>6)); out[1]=(char)(0x80|(cp&0x3F)); return 2; }
    if(cp<0x10000){ out[0]=(char)(0xE0|(cp>>12)); out[1]=(char)(0x80|((cp>>6)&0x3F));
        out[2]=(char)(0x80|(cp&0x3F)); return 3; }
    out[0]=(char)(0xF0|(cp>>18)); out[1]=(char)(0x80|((cp>>12)&0x3F));
    out[2]=(char)(0x80|((cp>>6)&0x3F)); out[3]=(char)(0x80|(cp&0x3F)); return 4;
}
static unsigned cp_case(unsigned cp,int upper){
    if(cp>='a'&&cp<='z') return upper?cp-32:cp;
    if(cp>='A'&&cp<='Z') return upper?cp:cp+32;
    if(cp>=0xC0&&cp<=0xDE&&cp!=0xD7) return upper?cp:cp+32;      /* À-Þ */
    if(cp>=0xE0&&cp<=0xFE&&cp!=0xF7) return upper?cp-32:cp;      /* à-þ */
    if(cp==0xFF) return upper?0x178:cp;                            /* ÿ <-> Ÿ */
    if(cp==0x178) return upper?cp:0xFF;
    if(cp==0x152) return upper?cp:0x153; if(cp==0x153) return upper?0x152:cp;
    if(cp==0x160) return upper?cp:0x161; if(cp==0x161) return upper?0x160:cp;
    if(cp==0x17D) return upper?cp:0x17E; if(cp==0x17E) return upper?0x17D:cp;
    if(cp>=0x100&&cp<=0x148) return (cp%2==0)==!!upper?cp:(upper?cp-1:cp+1); /* Āā..Ňň */
    if(cp>=0x14A&&cp<=0x177) return (cp%2==1)==!!upper?cp:(upper?cp-1:cp+1); /* Ŋŋ..ŷ */
    if(cp>=0x391&&cp<=0x3A1) return upper?cp:cp+32;               /* Greek Α-Ρ */
    if(cp>=0x3A3&&cp<=0x3AB) return upper?cp:cp+32;               /* Σ-Ϋ */
    if(cp>=0x3B1&&cp<=0x3C1) return upper?cp-32:cp;               /* α-ρ */
    if(cp==0x3C2) return upper?0x3A3:cp;                           /* ς -> Σ */
    if(cp>=0x3C3&&cp<=0x3CB) return upper?cp-32:cp;               /* σ-ϋ */
    if(cp>=0x410&&cp<=0x42F) return upper?cp:cp+32;               /* Cyrillic А-Я */
    if(cp>=0x430&&cp<=0x44F) return upper?cp-32:cp;               /* а-я */
    if(cp==0x401) return upper?cp:0x451; if(cp==0x451) return upper?0x401:cp; /* Ёё */
    return cp;
}
static char* str_case(const char* s,int upper){
    size_t cap=strlen(s)*2+8,len=0; char* r=malloc(cap);
    const unsigned char* p=(const unsigned char*)s;
    while(*p){ int adv; unsigned cp=utf8_decode(p,&adv);
        if(adv==1&&cp>=0x80){ if(len+2>=cap){cap*=2;r=realloc(r,cap);} r[len++]=(char)*p; p++; continue; }
        if(cp==0xDF&&upper){ if(len+3>=cap){cap*=2;r=realloc(r,cap);}
            r[len++]='S'; r[len++]='S'; p+=adv; continue; } /* ß -> SS */
        char tmp[4]; int n=utf8_encode(cp_case(cp,upper),tmp);
        if(len+n+1>=cap){cap*=2;r=realloc(r,cap);}
        memcpy(r+len,tmp,n); len+=n; p+=adv; }
    r[len]=0; return r;
}
static Value rumh_upper(Env* e,int line,const char* name){
    Value v=env_get(e,name,line); char* s=value_to_string(v);
    char* r=str_case(s,1); free(s); return v_str_own(r);
}
static Value rumh_lower(Env* e,int line,const char* name){
    Value v=env_get(e,name,line); char* s=value_to_string(v);
    char* r=str_case(s,0); free(s); return v_str_own(r);
}
static Value rumh_upper_value(Value v){ char* s=value_to_string(v);
    char* r=str_case(s,1); free(s); return v_str_own(r); }
static Value rumh_lower_value(Value v){ char* s=value_to_string(v);
    char* r=str_case(s,0); free(s); return v_str_own(r); }
static Value rumh_split(int line,Value v,Value sep){
    char* s=value_to_string(v); char* sp=value_to_string(sep);
    if(!sp[0])rumh_error(line,"الفاصل ما يمكنش يكون فارغاً.");
    Value r={0}; r.type=5; r.list=calloc(1,sizeof(List));
    char* cur=s; size_t sl=strlen(sp);
    while(1){ char* hit=strstr(cur,sp);
        if(!hit){ list_push(&r,v_str(cur)); break; }
        size_t n=hit-cur; char* part=malloc(n+1); memcpy(part,cur,n); part[n]=0;
        list_push(&r,v_str_own(part)); cur=hit+sl; }
    free(s);free(sp); return r;
}
static Value rumh_join(int line,Value v,Value sep){
    if(v.type!=5)rumh_error(line,"اجمع خاصها قائمة.");
    char* sp=value_to_string(sep); size_t cap=256,len=0; char* r=malloc(cap); r[0]=0;
    for(int i=0;i<v.list->len;i++){ char* part=value_to_string(v.list->items[i]);
        size_t need=len+strlen(part)+(i?strlen(sp):0)+1;
        while(need>cap){cap*=2;r=realloc(r,cap);}
        if(i){strcat(r,sp);len+=strlen(sp);} strcat(r,part); len+=strlen(part); free(part); }
    free(sp); return v_str_own(r);
}
static Value rumh_replace(int line,Value v,Value oldv,Value newv){
    (void)line; char* s=value_to_string(v); char* o=value_to_string(oldv); char* nw=value_to_string(newv);
    if(!o[0]){free(o);free(nw);return v_str_own(s);}
    size_t cap=strlen(s)+256,len=0; char* r=malloc(cap); r[0]=0; char* cur=s; size_t ol=strlen(o);
    while(1){ char* hit=strstr(cur,o);
        size_t chunk=hit?(size_t)(hit-cur):strlen(cur);
        while(len+chunk+strlen(nw)+1>cap){cap*=2;r=realloc(r,cap);}
        memcpy(r+len,cur,chunk); len+=chunk; r[len]=0;
        if(!hit)break;
        strcat(r,nw); len+=strlen(nw); cur=hit+ol; }
    free(s);free(o);free(nw); return v_str_own(r);
}

/* ===== مكتبة الأنماط: تعبيرات منتظمة POSIX ERE (regex.h) =====
   طابق/ابحث/استبدل_بنمط/قسّم_بنمط. لا \d ولا \w في POSIX:
   استعمل [0-9] و[[:digit:]] و[[:alpha:]] و[[:space:]].
   في الاستبدال: & هي المطابقة كاملة و\1..\9 مجموعات الالتقاط.
   محلية C.UTF-8 حتى تطابق النقطة حرفاً عربياً كاملاً لا بايتاً. */
static void regex_locale_once(void){ static int done; if(done)return; done=1;
    if(!setlocale(LC_CTYPE,"C.UTF-8")) setlocale(LC_CTYPE,"en_US.UTF-8"); }
static void regex_compile(int line,regex_t* re,const char* pat){
    regex_locale_once();
    int rc=regcomp(re,pat,REG_EXTENDED);
    if(rc){ char detail[256]; regerror(rc,re,detail,sizeof detail);
        char buf[1024]; snprintf(buf,sizeof buf,
            "النمط «%s» ما صحيحش: %s",pat,detail);
        rumh_error(line,buf); } }
static int regex_search_from(regex_t* re,const char* s,long from,
                             regmatch_t* pm,int nmatch){
    long len=(long)strlen(s); if(from>len) return 0;
    pm[0].rm_so=from; pm[0].rm_eo=len;
    int flags=REG_STARTEND|(from>0?REG_NOTBOL:0);
    return regexec(re,s,nmatch,pm,flags)==0; }
static int utf8_step(const char* s,long pos){
    unsigned char c=(unsigned char)s[pos];
    if(c<0x80) return 1; if((c&0xE0)==0xC0) return 2;
    if((c&0xF0)==0xE0) return 3; if((c&0xF8)==0xF0) return 4; return 1; }
static Value rumh_regex_match(int line,Value text,Value pat){
    char* s=value_to_string(text); char* p=value_to_string(pat);
    regex_t re; regex_compile(line,&re,p);
    regmatch_t pm[1]; int found=regex_search_from(&re,s,0,pm,1);
    regfree(&re); free(s); free(p); return v_bool(found); }
static Value rumh_regex_search(int line,Value text,Value pat){
    char* s=value_to_string(text); char* p=value_to_string(pat);
    regex_t re; regex_compile(line,&re,p);
    regmatch_t pm[1]; Value r=v_nil();
    if(regex_search_from(&re,s,0,pm,1)){
        long n=pm[0].rm_eo-pm[0].rm_so; char* m=malloc(n+1);
        memcpy(m,s+pm[0].rm_so,n); m[n]=0; r=v_str_own(m); }
    regfree(&re); free(s); free(p); return r; }
static void buf_append(char** buf,size_t* len,size_t* cap,
                       const char* part,size_t n){
    while(*len+n+1>*cap){ *cap*=2; *buf=realloc(*buf,*cap); }
    memcpy(*buf+*len,part,n); *len+=n; (*buf)[*len]=0; }
static Value rumh_regex_replace(int line,Value text,Value pat,Value repl){
    char* s=value_to_string(text); char* p=value_to_string(pat);
    char* rp=value_to_string(repl);
    regex_t re; regex_compile(line,&re,p);
    int nmatch=(int)re.re_nsub+1; if(nmatch>10)nmatch=10;
    regmatch_t pm[10];
    size_t cap=strlen(s)+256,len=0; char* out=malloc(cap); out[0]=0;
    long slen=(long)strlen(s),pos=0;
    while(pos<=slen){
        if(!regex_search_from(&re,s,pos,pm,nmatch)){
            buf_append(&out,&len,&cap,s+pos,slen-pos); break; }
        buf_append(&out,&len,&cap,s+pos,pm[0].rm_so-pos);
        for(const char* q=rp;*q;q++){
            if(*q=='&'){ buf_append(&out,&len,&cap,s+pm[0].rm_so,
                                     pm[0].rm_eo-pm[0].rm_so); }
            else if(*q=='\\'&&q[1]>='1'&&q[1]<='9'){
                int g=q[1]-'0'; q++;
                if(g<nmatch&&pm[g].rm_so>=0)
                    buf_append(&out,&len,&cap,s+pm[g].rm_so,
                               pm[g].rm_eo-pm[g].rm_so); }
            else if(*q=='\\'&&q[1]){ q++; buf_append(&out,&len,&cap,q,1); }
            else buf_append(&out,&len,&cap,q,1); }
        if(pm[0].rm_eo>pm[0].rm_so){ pos=pm[0].rm_eo; }
        else if(pm[0].rm_eo<slen){ int step=utf8_step(s,pm[0].rm_eo);
            buf_append(&out,&len,&cap,s+pm[0].rm_eo,step);
            pos=pm[0].rm_eo+step; }
        else break; }
    regfree(&re); free(s); free(p); free(rp); return v_str_own(out); }
static Value rumh_regex_split(int line,Value text,Value pat){
    char* s=value_to_string(text); char* p=value_to_string(pat);
    regex_t re; regex_compile(line,&re,p);
    Value r={0}; r.type=5; r.list=calloc(1,sizeof(List));
    regmatch_t pm[1]; long slen=(long)strlen(s),pos=0,last=0;
    long prev_nonempty_end=-1;
    while(pos<=slen){
        if(!regex_search_from(&re,s,pos,pm,1)) break;
        if(pm[0].rm_so==pm[0].rm_eo&&pm[0].rm_so==prev_nonempty_end){
            pos=pm[0].rm_eo+(pm[0].rm_eo<slen?utf8_step(s,pm[0].rm_eo):1);
            continue; }
        long n=pm[0].rm_so-last; char* part=malloc(n+1);
        memcpy(part,s+last,n); part[n]=0; list_push(&r,v_str_own(part));
        last=pm[0].rm_eo;
        if(pm[0].rm_eo>pm[0].rm_so){ pos=pm[0].rm_eo;
            prev_nonempty_end=pm[0].rm_eo; }
        else { prev_nonempty_end=-1;
            pos=pm[0].rm_eo+(pm[0].rm_eo<slen?utf8_step(s,pm[0].rm_eo):1); } }
    list_push(&r,v_str(s+last));
    regfree(&re); free(s); free(p); return r; }
static Value rumh_randint(int line,Value lo,Value hi){
    if(!is_num(lo)||!is_num(hi))rumh_error(line,"العشوائي خاصو أعداد.");
    long long a=(long long)as_double(lo),b=(long long)as_double(hi);
    if(b<a){long long t=a;a=b;b=t;}
    return v_int(a + (long long)(rand()%(b-a+1)));
}
static Value rumh_choice(int line,Value v){
    if(v.type==5){ if(!v.list->len)rumh_error(line,"القائمة فارغة.");
        return v.list->items[rand()%v.list->len]; }
    if(is_str(v)){ long n=str_cp(v); if(!n)rumh_error(line,"النص فارغ.");
        return v_str_own(utf8_at(str_cstr(v),rand()%(int)n)); }
    rumh_error(line,"اختر خاصها قائمة أو نص."); return v_nil();
}
static Value rumh_sqrt(int line,Value v){
    if(!is_num(v)||as_double(v)<0)rumh_error(line,"الجذر التربيعي خاصو عدداً ما سالبش.");
    return v_double(sqrt(as_double(v)));
}
static Value rumh_today(void){ char buf[32]; time_t t=time(NULL);
    strftime(buf,sizeof buf,"%Y-%m-%d",localtime(&t)); return v_str(buf); }
static Value rumh_now(void){ char buf[32]; time_t t=time(NULL);
    strftime(buf,sizeof buf,"%Y-%m-%d %H:%M:%S",localtime(&t)); return v_str(buf); }
static void rumh_sleep(Value v){ if(is_num(v)&&as_double(v)>0) usleep((useconds_t)(as_double(v)*1000000)); }
static void rumh_save_file(int line,Value v,const char* path,int append){
    FILE* f=fopen(path,append?"a":"w");
    if(!f)rumh_error(line,"ما قدرتش نفتح الملف.");
    char* s=value_to_string(v); fputs(s,f); free(s); fclose(f);
}
static Value rumh_read_file(int line,const char* path){
    FILE* f=fopen(path,"r"); if(!f)rumh_error(line,"الملف ما كاينش أو ما تقراش.");
    size_t cap=4096,len=0; char* buf=malloc(cap); size_t r;
    while((r=fread(buf+len,1,cap-len-1,f))>0){ len+=r;
        if(cap-len<1024){cap*=2;buf=realloc(buf,cap);} }
    fclose(f); buf[len]=0; return v_str_own(buf);
}
static void json_escape(FILE* mem,char** out,size_t* len,size_t* cap,const char* s){
    (void)mem;
    for(const unsigned char* p=(const unsigned char*)s;*p;p++){
        char tmp[8]; const char* add=NULL;
        if(*p=='"')add="\\\""; else if(*p=='\\')add="\\\\";
        else if(*p=='\n')add="\\n"; else if(*p=='\t')add="\\t";
        else { tmp[0]=*p;tmp[1]=0;add=tmp; }
        size_t need=*len+strlen(add)+1;
        while(need>*cap){*cap*=2;*out=realloc(*out,*cap);}
        strcat(*out,add); *len+=strlen(add);
    }
}
static void json_write(Value v,char** out,size_t* len,size_t* cap){
    char tmp[128];
    #define JADD(str) do{ size_t need=*len+strlen(str)+1; while(need>*cap){*cap*=2;*out=realloc(*out,*cap);} strcat(*out,str); *len+=strlen(str);}while(0)
    switch(v.type){
    case 0:JADD("null");break; case 1:JADD(v.i?"true":"false");break;
    case 2:snprintf(tmp,sizeof tmp,"%lld",v.i);JADD(tmp);break;
    case 3:snprintf(tmp,sizeof tmp,"%.10g",v.d);JADD(tmp);break;
    case 4:case 11:JADD("\"");json_escape(NULL,out,len,cap,str_cstr(v));JADD("\"");break;
    case 5:JADD("[");for(int i=0;i<v.list->len;i++){if(i)JADD(", ");json_write(v.list->items[i],out,len,cap);}JADD("]");break;
    case 6:case 7:JADD("{");for(int i=0;i<v.map->len;i++){if(i)JADD(", ");JADD("\"");
        json_escape(NULL,out,len,cap,v.map->keys[i]);JADD("\": ");
        json_write(v.map->vals[i],out,len,cap);}JADD("}");break;
    default:JADD("null");break;
    }
    #undef JADD
}
static Value rumh_to_json(Value v){
    size_t cap=1024,len=0; char* out=malloc(cap); out[0]=0;
    json_write(v,&out,&len,&cap); return v_str_own(out);
}
static Value rumh_ask_value(int line,const char* prompt,int numeric){
    printf("%s",prompt); fflush(stdout);
    char buf[8192];
    if(!fgets(buf,sizeof buf,stdin)) return numeric?v_int(0):v_str("");
    size_t n=strlen(buf); while(n&&(buf[n-1]=='\n'||buf[n-1]=='\r'))buf[--n]=0;
    if(numeric){ char* end; double d=strtod(buf,&end);
        if(end==buf)rumh_error(line,"الجواب خاصو يكون عدداً.");
        return (d==floor(d))?v_int((long long)d):v_double(d); }
    return v_str(buf); }
static void rumh_ask(Env* e,int line,const char* prompt,int numeric,const char* name){
    env_set(e,name,rumh_ask_value(line,prompt,numeric)); }
/* functions & classes */
static Value rumh_gen_start_fn(int line,RumhFn fn,Env* closure,
                               Value* args,int nargs);
static void register_function_gen(Env* env,const char* name,RumhFn fn,
                                  int nparams,int is_gen){
    /* دالة قيمة تلتقط بيئة تعريفها (إغلاق معجمي) وتُربط في البيئة الحالية */
    Value v={0}; v.type=9; v.s=(char*)intern_cached(name,1); v.fn=fn;
    v.closure=env; v.nparams=nparams; v.is_gen=is_gen;
    env_define(env,name,v);
    for(int i=0;i<fn_count;i++) if(fn_registry[i].name==v.s){
        fn_registry[i].fn=fn; fn_registry[i].nparams=nparams;
        fn_registry[i].closure=env; fn_registry[i].is_gen=is_gen; return; }
    if(fn_count>=fn_cap){fn_cap=fn_cap?fn_cap*2:16;
        fn_registry=realloc(fn_registry,fn_cap*sizeof(FnEntry));}
    fn_registry[fn_count].name=v.s;
    fn_registry[fn_count].fn=fn; fn_registry[fn_count].nparams=nparams;
    fn_registry[fn_count].closure=env; fn_registry[fn_count].is_gen=is_gen;
    fn_count++;
}
static void register_function_env(Env* env,const char* name,RumhFn fn,int nparams){
    register_function_gen(env,name,fn,nparams,0);
}
static void register_generator_env(Env* env,const char* name,RumhFn fn,int nparams){
    register_function_gen(env,name,fn,nparams,1);
}
static void register_function(const char* name,RumhFn fn,int nparams){
    register_function_env(global_env,name,fn,nparams);
}
static Value rumh_call_args(Env* e,int line,const char* name,
                            Value* args,int nargs){
    const char* ikey=intern_cached(name,0);
    if(ikey) for(Env* c=e;c;c=c->parent){ Value fv;
        if(env_lookup_key(c,ikey,&fv)){
            if(fv.type==9){
                if(fv.nparams!=nargs){
                    char buf[512]; snprintf(buf,sizeof buf,"الدالة «%s» كتستقبل %d وسائط، ونتا عطيتيها %d.",
                        name,fv.nparams,nargs);
                    rumh_error(line,buf);
                }
                if(fv.is_gen) return rumh_gen_start_fn(
                    line,fv.fn,fv.closure?fv.closure:e,args,nargs);
                return fv.fn(fv.closure?fv.closure:e,args,nargs,line);
            }
            break;
        }
    }
    for(int i=0;i<fn_count;i++) if(fn_registry[i].name==ikey){
        if(fn_registry[i].nparams!=nargs){
            char buf[512]; snprintf(buf,sizeof buf,"الدالة «%s» كتستقبل %d وسائط، ونتا عطيتيها %d.",
                name,fn_registry[i].nparams,nargs);
            rumh_error(line,buf);
        }
        if(fn_registry[i].is_gen) return rumh_gen_start_fn(
            line,fn_registry[i].fn,
            fn_registry[i].closure?fn_registry[i].closure:e,args,nargs);
        return fn_registry[i].fn(fn_registry[i].closure?fn_registry[i].closure:e,
                                 args,nargs,line);
    }
    char buf[512]; snprintf(buf,sizeof buf,"ما عرفتش الدالة «%s».",name);
    rumh_error(line,buf); return v_nil();
}
static Value rumh_call(Env* e,int line,const char* name,int nargs,...){
    Value args[64]; va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs&&i<64;i++)args[i]=va_arg(ap,Value);
    va_end(ap);
    return rumh_call_args(e,line,name,args,nargs);
}
/* مزخرفة: «مزخرفة بـقياس» قبل دالة — قياس تستقبل الدالة الأصلية
   قيمة وترجع دالة مغلفة تحل محلها في البيئة والسجل. */
static void rumh_apply_decorator(Env* e,int line,const char* dec_name,
                                 const char* fn_name){
    Value fn=env_get(e,fn_name,line);
    Value wrapped=rumh_call(e,line,dec_name,1,fn);
    if(wrapped.type!=9){
        char buf[512]; snprintf(buf,sizeof buf,
            "المزخرفة «%s» خاصها ترجع دالة مغلفة.",dec_name);
        rumh_error(line,buf); }
    env_define(e,fn_name,wrapped);
    const char* ikey=intern_cached(fn_name,0);
    for(int i=0;i<fn_count;i++) if(fn_registry[i].name==ikey){
        fn_registry[i].fn=wrapped.fn;
        fn_registry[i].nparams=wrapped.nparams;
        fn_registry[i].closure=wrapped.closure;
        fn_registry[i].is_gen=wrapped.is_gen; break; }
}
static RumhClass* find_class(const char* name){
    for(int i=0;i<class_count;i++) if(!strcmp(class_registry[i]->name,name))return class_registry[i];
    return NULL;
}
static RumhClass* register_class(int line,const char* name,const char* parent,
                                 int nfields,const char** fields){
    RumhClass* c=calloc(1,sizeof(RumhClass)); c->name=xstrdup(name);
    if(parent){ c->parent=find_class(parent);
        if(!c->parent){ char buf[512];
            snprintf(buf,sizeof buf,"الصنف الأب «%s» ما معرفش.",parent);
            rumh_error(line,buf); } }
    c->nfields=nfields; c->fields=malloc(sizeof(char*)*(nfields?nfields:1));
    for(int i=0;i<nfields;i++)c->fields[i]=xstrdup(fields[i]);
    RumhClass* old=find_class(name);
    if(old){ *old=*c; return old; }
    if(class_count>=class_cap){class_cap=class_cap?class_cap*2:16;
        class_registry=realloc(class_registry,class_cap*sizeof(RumhClass*));}
    class_registry[class_count++]=c; return c;
}
static void class_add_method_gen(RumhClass* c,const char* name,RumhFn fn,
                                 int nparams,int is_gen){
    for(int i=0;i<c->nmethods;i++) if(!strcmp(c->mnames[i],name)){
        c->mfns[i]=fn;c->mparams[i]=nparams;c->mgens[i]=is_gen;
        c->mclosures[i]=NULL;return; }
    c->mnames=realloc(c->mnames,(c->nmethods+1)*sizeof(char*));
    c->mfns=realloc(c->mfns,(c->nmethods+1)*sizeof(RumhFn));
    c->mparams=realloc(c->mparams,(c->nmethods+1)*sizeof(int));
    c->mgens=realloc(c->mgens,(c->nmethods+1)*sizeof(int));
    c->mclosures=realloc(c->mclosures,(c->nmethods+1)*sizeof(Env*));
    c->mnames[c->nmethods]=xstrdup(name);
    c->mfns[c->nmethods]=fn; c->mparams[c->nmethods]=nparams;
    c->mgens[c->nmethods]=is_gen; c->mclosures[c->nmethods]=NULL;
    c->nmethods++;
}
static void class_add_method(RumhClass* c,const char* name,RumhFn fn,int nparams){
    class_add_method_gen(c,name,fn,nparams,0);
}
/* مزخرفة على أسلوب صنف: المغلفة تستقبل نفسه أولاً كالأصلية. */
static void rumh_class_apply_decorator(Env* e,int line,RumhClass* c,
                                       const char* method,
                                       const char* dec_name){
    for(int i=0;i<c->nmethods;i++) if(!strcmp(c->mnames[i],method)){
        Value fn={0}; fn.type=9; fn.s=(char*)intern_cached(method,1);
        fn.fn=c->mfns[i]; fn.closure=e;
        fn.nparams=c->mparams[i]+1; fn.is_gen=c->mgens[i];
        Value wrapped=rumh_call(e,line,dec_name,1,fn);
        if(wrapped.type!=9||wrapped.nparams<1){
            char buf[512]; snprintf(buf,sizeof buf,
                "المزخرفة «%s» خاصها ترجع دالة مغلفة.",dec_name);
            rumh_error(line,buf); }
        c->mfns[i]=wrapped.fn; c->mparams[i]=wrapped.nparams-1;
        c->mgens[i]=wrapped.is_gen; c->mclosures[i]=wrapped.closure;
        return;
    }
    rumh_error(line,"ما لقيتش الأسلوب باش نزخرفو.");
}
static void collect_fields(RumhClass* c,Map* m){
    if(c->parent)collect_fields(c->parent,m);
    for(int i=0;i<c->nfields;i++){ Value t; if(!map_get(m,c->fields[i],&t))map_set(m,c->fields[i],v_nil()); }
}
static Value v_class(RumhClass* c){ Value v={0}; v.type=8; v.klass=c; return v; }
static void rumh_map_set_field(Map* m,const char* field,Value val);
static Value rumh_new(Env* e,int line,const char* class_name,int n,...){
    RumhClass* c=NULL; Value cv;
    for(Env* cur=e;cur;cur=cur->parent)
        if(env_lookup(cur,class_name,&cv)){ if(cv.type==8)c=cv.klass; break; }
    if(!c)c=find_class(class_name);
    if(!c){ char buf[512]; snprintf(buf,sizeof buf,"ما عرفتش الصنف «%s».",class_name);
        rumh_error(line,buf); }
    Value v={0}; v.type=7; v.klass=c; v.map=calloc(1,sizeof(Map));
    collect_fields(c,v.map);
    va_list ap; va_start(ap,n);
    for(int i=0;i<n;i++){ const char* k=va_arg(ap,const char*); Value val=va_arg(ap,Value);
        rumh_map_set_field(v.map,k,val); }
    va_end(ap); return v;
}
/* معلومة بأل أو بلا أل: عمر التلميذ يجد العمر، ولغة الكتاب يجد لغة */
static int rumh_map_get_field(Map* m,const char* field,Value* out){
    if(map_get(m,field,out))return 1;
    if(!strncmp(field,"ال",4)&&field[4])
        return map_get(m,field+4,out);
    char* alt=malloc(strlen(field)+5);
    strcpy(alt,"ال"); strcat(alt,field);
    int found=map_get(m,alt,out); free(alt); return found;
}
static void rumh_map_set_field(Map* m,const char* field,Value val){
    Value t;
    if(map_get(m,field,&t)){ map_set(m,field,val); return; }
    if(!strncmp(field,"ال",4)&&field[4]&&map_get(m,field+4,&t)){
        map_set(m,field+4,val); return; }
    if(strncmp(field,"ال",4)){
        char* alt=malloc(strlen(field)+5);
        strcpy(alt,"ال"); strcat(alt,field);
        if(map_get(m,alt,&t)){ map_set(m,alt,val); free(alt); return; }
        free(alt);
    }
    map_set(m,field,val);
}
static Value rumh_field(Env* e,int line,const char* obj,const char* field){
    Value v=env_get(e,obj,line);
    if(v.type==6||v.type==7){ Value t;
        if(rumh_map_get_field(v.map,field,&t))return t;
        char buf[512]; snprintf(buf,sizeof buf,"ما كايناش معلومة «%s» هنا.",field);
        rumh_error(line,buf); }
    rumh_error(line,"هاد القيمة ما عندهاش معلومات."); return v_nil();
}
static Value rumh_field_value(int line,Value v,const char* field){
    if(v.type==6||v.type==7){ Value t;
        if(rumh_map_get_field(v.map,field,&t))return t;
        char buf[512]; snprintf(buf,sizeof buf,"ما كايناش معلومة «%s» هنا.",field);
        rumh_error(line,buf); }
    rumh_error(line,"هاد القيمة ما عندهاش معلومات."); return v_nil(); }
static Value rumh_field_dynamic_value(int line,Value v,Value key){
    char* k=value_to_string(key);
    Value r=rumh_field_value(line,v,k); free(k); return r; }
static void rumh_set_field_value(int line,Value v,const char* field,Value val){
    if(v.type==6||v.type==7){ rumh_map_set_field(v.map,field,val); return; }
    rumh_error(line,"هاد القيمة ما عندهاش معلومات."); }
static Value rumh_field_dynamic(Env* e,int line,const char* obj,Value key){
    char* k=value_to_string(key);
    Value r=rumh_field(e,line,obj,k); free(k); return r;
}
static void rumh_set_field(Env* e,int line,const char* obj,const char* field,Value val){
    Value v=env_get(e,obj,line);
    if(v.type==6||v.type==7){ rumh_map_set_field(v.map,field,val); return; }
    rumh_error(line,"هاد القيمة ما عندهاش معلومات.");
}
static Value rumh_method_value(Env* e,int line,Value self,
                               const char* method,int nargs,...){
    Value args[64]; va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs&&i<64;i++)args[i]=va_arg(ap,Value);
    va_end(ap);
    if(self.type==6){ Value fv;
        if(map_get(self.map,method,&fv)&&fv.type==9){
            if(fv.nparams!=nargs)rumh_error(line,"عدد الوسائط ما صحيحش.");
            if(fv.is_gen) return rumh_gen_start_fn(
                line,fv.fn,fv.closure?fv.closure:e,args,nargs);
            return fv.fn(fv.closure?fv.closure:e,args,nargs,line);
        }
        char buf[512]; snprintf(buf,sizeof buf,"ما كايناش دالة «%s» هنا.",method);
        rumh_error(line,buf);
    }
    if(self.type!=7)rumh_error(line,"النداء خاصو يكون على شيء من صنف.");
    for(RumhClass* c=self.klass;c;c=c->parent)
        for(int i=0;i<c->nmethods;i++) if(!strcmp(c->mnames[i],method)){
            if(c->mparams[i]!=nargs){
                char buf[512]; snprintf(buf,sizeof buf,"الدالة «%s» كتستقبل %d وسائط، ونتا عطيتيها %d.",
                    method,c->mparams[i],nargs);
                rumh_error(line,buf);
            }
            Value full[65]; full[0]=self;
            for(int j=0;j<nargs;j++)full[j+1]=args[j];
            if(c->mgens[i]) return rumh_gen_start_fn(
                line,c->mfns[i],c->mclosures[i]?c->mclosures[i]:e,
                full,nargs+1);
            return c->mfns[i](c->mclosures[i]?c->mclosures[i]:e,
                              full,nargs+1,line);
        }
    char buf[512]; snprintf(buf,sizeof buf,"الصنف ما عندوش دالة «%s».",method);
    rumh_error(line,buf); return v_nil(); }
static Value rumh_method(Env* e,int line,const char* obj,const char* method,int nargs,...){
    Value self=env_get(e,obj,line);
    Value args[64]; va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs&&i<64;i++)args[i]=va_arg(ap,Value);
    va_end(ap);
    /* تفويض بلا إعادة تمرير varargs: نفس منطق القيمة عبر مصفوفة */
    if(self.type==6){ Value fv;
        if(map_get(self.map,method,&fv)&&fv.type==9){
            if(fv.nparams!=nargs)rumh_error(line,"عدد الوسائط ما صحيحش.");
            if(fv.is_gen) return rumh_gen_start_fn(
                line,fv.fn,fv.closure?fv.closure:e,args,nargs);
            return fv.fn(fv.closure?fv.closure:e,args,nargs,line);
        }
        char buf[512]; snprintf(buf,sizeof buf,"ما كايناش دالة «%s» هنا.",method);
        rumh_error(line,buf);
    }
    if(self.type!=7)rumh_error(line,"النداء خاصو يكون على شيء من صنف.");
    for(RumhClass* c=self.klass;c;c=c->parent)
        for(int i=0;i<c->nmethods;i++) if(!strcmp(c->mnames[i],method)){
            if(c->mparams[i]!=nargs){
                char buf[512]; snprintf(buf,sizeof buf,"الدالة «%s» كتستقبل %d وسائط، ونتا عطيتيها %d.",
                    method,c->mparams[i],nargs);
                rumh_error(line,buf);
            }
            Value full[65]; full[0]=self;
            for(int j=0;j<nargs;j++)full[j+1]=args[j];
            if(c->mgens[i]) return rumh_gen_start_fn(
                line,c->mfns[i],c->mclosures[i]?c->mclosures[i]:e,
                full,nargs+1);
            return c->mfns[i](c->mclosures[i]?c->mclosures[i]:e,
                              full,nargs+1,line);
        }
    char buf[512]; snprintf(buf,sizeof buf,"الصنف ما عندوش دالة «%s».",method);
    rumh_error(line,buf); return v_nil(); }
/* ===== الشبكة والتخزين والمكتبات — أصلي بلا Python ===== */
/* libcurl وlibsqlite3 تُفتحان وقت التشغيل بـdlopen إن وُجدتا،
   وإلا: HTTP بمقابس مباشرة، وتخزين بملف مفتاح/قيمة. */

/* --- SHA-256 (تنفيذ C خاص برُمح) --- */
static const unsigned int SHA_K[64]={
0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
#define ROR(x,n) (((x)>>(n))|((x)<<(32-(n))))
static Value rumh_sha256(Value v){
    char* msg=value_to_string(v);
    size_t len=strlen(msg);
    unsigned int h[8]={0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                       0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    size_t padded=((len+9+63)/64)*64;
    unsigned char* buf=calloc(1,padded);
    memcpy(buf,msg,len); buf[len]=0x80;
    unsigned long long bits=(unsigned long long)len*8;
    for(int i=0;i<8;i++) buf[padded-1-i]=(bits>>(8*i))&0xff;
    for(size_t off=0;off<padded;off+=64){
        unsigned int w[64];
        for(int i=0;i<16;i++)
            w[i]=(buf[off+4*i]<<24)|(buf[off+4*i+1]<<16)|(buf[off+4*i+2]<<8)|buf[off+4*i+3];
        for(int i=16;i<64;i++){
            unsigned int s0=ROR(w[i-15],7)^ROR(w[i-15],18)^(w[i-15]>>3);
            unsigned int s1=ROR(w[i-2],17)^ROR(w[i-2],19)^(w[i-2]>>10);
            w[i]=w[i-16]+s0+w[i-7]+s1;
        }
        unsigned int a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7];
        for(int i=0;i<64;i++){
            unsigned int S1=ROR(e,6)^ROR(e,11)^ROR(e,25);
            unsigned int ch=(e&f)^(~e&g);
            unsigned int t1=hh+S1+ch+SHA_K[i]+w[i];
            unsigned int S0=ROR(a,2)^ROR(a,13)^ROR(a,22);
            unsigned int maj=(a&b)^(a&c)^(b&c);
            unsigned int t2=S0+maj;
            hh=g;g=f;f=e;e=d+t1;d=c;c=b;b=a;a=t1+t2;
        }
        h[0]+=a;h[1]+=b;h[2]+=c;h[3]+=d;h[4]+=e;h[5]+=f;h[6]+=g;h[7]+=hh;
    }
    free(buf); free(msg);
    char out[65];
    for(int i=0;i<8;i++) snprintf(out+8*i,9,"%08x",h[i]);
    return v_str(out);
}

/* --- تحليل JSON إلى قيم رُمح --- */
typedef struct { const char* p; int line; } JsonParser;
static Value json_value(JsonParser* j);
static void json_ws(JsonParser* j){ while(*j->p==' '||*j->p=='\n'||*j->p=='\t'||*j->p=='\r') j->p++; }
static char* json_string(JsonParser* j){
    if(*j->p!='"') rumh_error(j->line,"JSON ما صحيحش: كنت أنتظر نصاً.");
    j->p++;
    size_t cap=64,len=0; char* out=malloc(cap);
    while(*j->p && *j->p!='"'){
        char tmp[8]; int tn=1;
        if(*j->p=='\\'){ j->p++;
            switch(*j->p){ case 'n':tmp[0]='\n';break; case 't':tmp[0]='\t';break;
                case 'r':tmp[0]='\r';break; case 'u':{
                    unsigned int cp=0;
                    for(int i=0;i<4;i++){ j->p++; cp*=16;
                        cp+= isdigit((unsigned char)*j->p)?*j->p-'0'
                            : (tolower((unsigned char)*j->p)-'a'+10); }
                    if(cp<0x80){tmp[0]=cp;tn=1;}
                    else if(cp<0x800){tmp[0]=0xC0|(cp>>6);tmp[1]=0x80|(cp&63);tn=2;}
                    else{tmp[0]=0xE0|(cp>>12);tmp[1]=0x80|((cp>>6)&63);tmp[2]=0x80|(cp&63);tn=3;}
                    break; }
                default:tmp[0]=*j->p;break; }
            j->p++;
        } else { tmp[0]=*j->p; j->p++; }
        if(len+tn+1>cap){cap*=2;out=realloc(out,cap);}
        memcpy(out+len,tmp,tn); len+=tn;
    }
    if(*j->p!='"') rumh_error(j->line,"JSON ما صحيحش: نص ما تسدّش.");
    j->p++; out[len]=0; return out;
}
static Value json_value(JsonParser* j){
    json_ws(j);
    if(*j->p=='{'){ j->p++; Value v={0}; v.type=6; v.map=calloc(1,sizeof(Map));
        json_ws(j);
        if(*j->p=='}'){j->p++;return v;}
        while(1){ json_ws(j); char* k=json_string(j); json_ws(j);
            if(*j->p!=':') rumh_error(j->line,"JSON ما صحيحش: كنت أنتظر «:».");
            j->p++; Value val=json_value(j); map_set(v.map,k,val); free(k);
            json_ws(j);
            if(*j->p==','){j->p++;continue;}
            if(*j->p=='}'){j->p++;break;}
            rumh_error(j->line,"JSON ما صحيحش."); }
        return v; }
    if(*j->p=='['){ j->p++; Value v={0}; v.type=5; v.list=calloc(1,sizeof(List));
        json_ws(j);
        if(*j->p==']'){j->p++;return v;}
        while(1){ list_push(&v,json_value(j)); json_ws(j);
            if(*j->p==','){j->p++;continue;}
            if(*j->p==']'){j->p++;break;}
            rumh_error(j->line,"JSON ما صحيحش."); }
        return v; }
    if(*j->p=='"') return v_str_own(json_string(j));
    if(!strncmp(j->p,"true",4)){j->p+=4;return v_bool(1);}
    if(!strncmp(j->p,"false",5)){j->p+=5;return v_bool(0);}
    if(!strncmp(j->p,"null",4)){j->p+=4;return v_nil();}
    char* end; double d=strtod(j->p,&end);
    if(end==j->p) rumh_error(j->line,"JSON ما صحيحش.");
    j->p=end;
    return d==floor(d)&&fabs(d)<9e15?v_int((long long)d):v_double(d);
}
static Value rumh_json_parse(int line,Value v){
    char* s=value_to_string(v);
    JsonParser j={s,line};
    Value r=json_value(&j);
    json_ws(&j);
    if(*j.p) rumh_error(line,"JSON ما صحيحش: زوائد بعد القيمة.");
    free(s); return r;
}

/* ===== مهام متوازية: عملية فرعية لكل مهمة (fork) =====
   مكتبة التشغيل ليست آمنة للخيوط (بيئات وجدول أسماء وtry_stack
   عامة)، فالمهمة عملية فرعية معزولة: ترى نسخة من حالة البرنامج
   لحظة البدء، وتعديلاتها لا ترجع للأب إلا قيمة النتيجة (تُمرَّر
   JSON: أعداد ونصوص وصحيح/خطأ ولاشيء وقوائم وبطاقات؛ الأشياء
   والدوال لا تُمرَّر). خطأ المهمة يرجع للأب عند طلب النتيجة. */
static int task_serializable(Value v){
    switch(v.type){ case 0: case 1: case 2: case 3: case 4: case 11:
        return 1;
    case 5: for(int i=0;i<v.list->len;i++)
                if(!task_serializable(v.list->items[i])) return 0;
            return 1;
    case 6: for(int i=0;i<v.map->len;i++)
                if(!task_serializable(v.map->vals[i])) return 0;
            return 1;
    default: return 0; } }
static Value rumh_task_start(Env* e,int line,const char* name,
                             int nargs,...){
    Value args[64]; va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs&&i<64;i++)args[i]=va_arg(ap,Value);
    va_end(ap);
    int fds[2];
    if(pipe(fds)!=0) rumh_error(line,"ما قدرتش نبدأ المهمة.");
    fflush(stdout); fflush(stderr);
    pid_t pid=fork();
    if(pid<0){ close(fds[0]); close(fds[1]);
        rumh_error(line,"ما قدرتش نبدأ المهمة."); }
    if(pid==0){ /* الابن: ينفذ ويرسل النتيجة ثم يخرج */
        close(fds[0]);
        try_depth=0; /* لا ترث محاولات الأب */
        jmp_buf jb; try_push(&jb);
        if(setjmp(jb)==0){
            Value r=rumh_call_args(e,line,name,args,nargs);
            try_pop();
            if(!task_serializable(r)){
                const char* m="Eنتيجة المهمة خاصها تكون عدداً أو نصاً أو قائمة أو بطاقة، ماشي شيء من صنف أو دالة.";
                (void)!write(fds[1],m,strlen(m));
            } else {
                char* j=value_to_string(rumh_to_json(r));
                (void)!write(fds[1],"O",1);
                (void)!write(fds[1],j,strlen(j));
            }
        } else {
            char buf[1200];
            int n=snprintf(buf,sizeof buf,"E%s (في السطر %d)",
                           rumh_last_error,rumh_last_error_line);
            (void)!write(fds[1],buf,n);
        }
        fflush(stdout); fflush(stderr);
        close(fds[1]);
        _exit(0);
    }
    close(fds[1]);
    Task* t=calloc(1,sizeof(Task));
    t->pid=pid; t->fd=fds[0];
    Value v={0}; v.type=12; v.task=t; return v;
}
static Value rumh_task_result(int line,Value v){
    if(v.type!=12) rumh_error(line,"نتيجة مهمة خاصها مهمة بدات بـ«ابدأ مهمة».");
    Task* t=v.task;
    if(t->has_result) return t->result;
    if(t->err) rumh_error(line,t->err);
    size_t cap=4096,len=0; char* buf=malloc(cap); ssize_t r;
    while((r=read(t->fd,buf+len,cap-len-1))>0){ len+=r;
        if(cap-len<1024){ cap*=2; buf=realloc(buf,cap); } }
    buf[len]=0; close(t->fd);
    int status=0; while(waitpid(t->pid,&status,0)<0&&errno==EINTR){}
    t->done=1;
    if(len==0||buf[0]=='E'){
        char msg[1400];
        if(len>1) snprintf(msg,sizeof msg,"المهمة وقع فيها خطأ: %s",buf+1);
        else snprintf(msg,sizeof msg,
            "المهمة سالات بلا نتيجة (رمز الخروج %d).",
            WIFEXITED(status)?WEXITSTATUS(status):-1);
        t->err=xstrdup(msg); free(buf);
        rumh_error(line,t->err);
    }
    Value parsed=rumh_json_parse(line,v_str(buf+1));
    free(buf);
    t->result=parsed; t->has_result=1;
    return parsed;
}
/* ===== مولدات كسولة: عملية فرعية تتوقف عند كل «أعط» =====
   البروتوكول: الأب يكتب N لطلب قيمة أو Q للإغلاق؛ الابن يرد
   «O <طول>\n<JSON>» أو «D\n» عند النهاية أو «E <طول>\n<رسالة>».
   الابن ينتظر أول N قبل تنفيذ الجسم (كسول فعلاً)، و«أعط» ترسل
   القيمة وتنتظر الطلب التالي. تعديلات المولد لا ترجع للأب. */
static int gen_rfd=-1, gen_wfd=-1; /* في عملية الابن فقط */
static int gen_write_all(int fd,const char* buf,size_t n){
    while(n){ ssize_t w=write(fd,buf,n);
        if(w<0){ if(errno==EINTR)continue; return 0; }
        buf+=w; n-=(size_t)w; }
    return 1;
}
static int gen_read_all(int fd,char* buf,size_t n){
    while(n){ ssize_t r=read(fd,buf,n);
        if(r<0){ if(errno==EINTR)continue; return 0; }
        if(r==0) return 0;
        buf+=r; n-=(size_t)r; }
    return 1;
}
static void gen_send(int fd,char kind,const char* payload){
    char head[40]; int hn=snprintf(head,sizeof head,"%c %zu\n",kind,
                                   payload?strlen(payload):0);
    gen_write_all(fd,head,(size_t)hn);
    if(payload) gen_write_all(fd,payload,strlen(payload));
}
static void rumh_yield(int line,Value v){
    if(gen_wfd<0)
        rumh_error(line,"«أعط» تخدم غير داخل دالة مولدة.");
    if(!task_serializable(v))
        rumh_error(line,"قيمة «أعط» خاصها تكون عدداً أو نصاً أو قائمة أو بطاقة، ماشي شيء من صنف أو دالة أو مولد.");
    char* j=value_to_string(rumh_to_json(v));
    fflush(stdout); fflush(stderr);
    gen_send(gen_wfd,'O',j); free(j);
    char req=0;
    if(!gen_read_all(gen_rfd,&req,1)||req=='Q') _exit(0);
}
static Value rumh_gen_start_fn(int line,RumhFn fn,Env* closure,
                               Value* args,int nargs){
    int down[2],up[2];
    if(pipe(down)!=0||pipe(up)!=0)
        rumh_error(line,"ما قدرتش نبدأ المولد.");
    fflush(stdout); fflush(stderr);
    pid_t pid=fork();
    if(pid<0){ close(down[0]);close(down[1]);close(up[0]);close(up[1]);
        rumh_error(line,"ما قدرتش نبدأ المولد."); }
    if(pid==0){ /* الابن: ينتظر أول طلب قبل تنفيذ الجسم */
        close(down[1]); close(up[0]);
        gen_rfd=down[0]; gen_wfd=up[1];
        char req=0;
        if(!gen_read_all(gen_rfd,&req,1)||req=='Q') _exit(0);
        try_depth=0;
        jmp_buf jb; try_push(&jb);
        if(setjmp(jb)==0){
            (void)fn(closure,args,nargs,line);
            try_pop();
            fflush(stdout); fflush(stderr);
            gen_send(gen_wfd,'D',NULL);
        } else {
            char buf[1200];
            snprintf(buf,sizeof buf,"%s (في السطر %d)",
                     rumh_last_error,rumh_last_error_line);
            fflush(stdout); fflush(stderr);
            gen_send(gen_wfd,'E',buf);
        }
        _exit(0);
    }
    close(down[0]); close(up[1]);
    Gen* g=calloc(1,sizeof(Gen));
    g->pid=pid; g->rfd=up[0]; g->wfd=down[1];
    Value v={0}; v.type=13; v.gen=g; return v;
}
static void rumh_gen_close(Value v){
    if(v.type!=13||v.gen->done) return;
    Gen* g=v.gen; g->done=1;
    (void)gen_write_all(g->wfd,"Q",1);
    close(g->wfd); close(g->rfd);
    int status=0; while(waitpid(g->pid,&status,0)<0&&errno==EINTR){}
}
static int rumh_gen_next(int line,Value v,Value* out){
    if(v.type!=13)
        rumh_error(line,"«التالي» و«لكل» على مولد خاصهم مولداً من دالة مولدة.");
    Gen* g=v.gen;
    if(g->done) return 0;
    fflush(stdout);
    if(!gen_write_all(g->wfd,"N",1)){ rumh_gen_close(v); return 0; }
    char head[64]; size_t hn=0;
    while(hn<sizeof head-1){
        char ch; if(!gen_read_all(g->rfd,&ch,1)) break;
        if(ch=='\n') break;
        head[hn++]=ch;
    }
    head[hn]=0;
    if(hn==0){ rumh_gen_close(v); return 0; }
    char kind=head[0]; long plen=strtol(head+1,NULL,10);
    if(kind=='D'){ g->done=1; close(g->wfd); close(g->rfd);
        int status=0; while(waitpid(g->pid,&status,0)<0&&errno==EINTR){}
        return 0; }
    char* payload=malloc((size_t)plen+1);
    if(plen<0||!gen_read_all(g->rfd,payload,(size_t)plen)){
        free(payload); rumh_gen_close(v); return 0; }
    payload[plen]=0;
    if(kind=='E'){
        char msg[1400];
        snprintf(msg,sizeof msg,"المولد وقع فيه خطأ: %s",payload);
        free(payload);
        g->done=1; close(g->wfd); close(g->rfd);
        int status=0; while(waitpid(g->pid,&status,0)<0&&errno==EINTR){}
        rumh_error(line,msg);
    }
    *out=rumh_json_parse(line,v_str(payload));
    free(payload);
    return 1;
}
static Value rumh_gen_next_value(int line,Value v){
    Value out; return rumh_gen_next(line,v,&out)?out:v_nil();
}
static Value rumh_date_part(int line,const char* part,Value v){
    char* s=value_to_string(v); int y,m,d;
    if(sscanf(s,"%d-%d-%d",&y,&m,&d)!=3){
        free(s); rumh_error(line,"التاريخ خاصو يكون بحال 2026-12-19."); }
    free(s);
    if(!strcmp(part,"year"))return v_int(y);
    if(!strcmp(part,"month"))return v_int(m);
    return v_int(d);
}

/* --- مكتبة التاريخ الموسعة: نصوص «2026-12-19» أو مع وقت --- */
static int rumh_parse_date(int line,Value v,struct tm* out,int* has_time){
    char* s=value_to_string(v); memset(out,0,sizeof *out);
    int y,mo,d,h=0,mi=0,se=0; char tail=0;
    int n=sscanf(s,"%d-%d-%d %d:%d:%d%c",&y,&mo,&d,&h,&mi,&se,&tail);
    if(n<3||(n>3&&n<6)||n>6||y<1||mo<1||mo>12||d<1||d>31||
       h<0||h>23||mi<0||mi>59||se<0||se>60){
        free(s); rumh_error(line,"التاريخ خاصو يكون بحال 2026-12-19 أو 2026-12-19 13:05:09."); }
    free(s);
    out->tm_year=y-1900; out->tm_mon=mo-1; out->tm_mday=d;
    out->tm_hour=h; out->tm_min=mi; out->tm_sec=se; out->tm_isdst=-1;
    if(has_time)*has_time=(n>=6);
    /* تطبيع/تحقق: mktime يصحح الأيام الفائضة، فنقارن رجوعاً */
    struct tm chk=*out; if(mktime(&chk)==(time_t)-1||
       chk.tm_year!=out->tm_year||chk.tm_mon!=out->tm_mon||
       chk.tm_mday!=out->tm_mday)
        rumh_error(line,"هاد التاريخ ما كاينش في التقويم.");
    *out=chk; return 1;
}
static Value rumh_date_now(void){ char buf[32]; time_t t=time(NULL);
    strftime(buf,sizeof buf,"%Y-%m-%d %H:%M:%S",localtime(&t)); return v_str(buf); }
static Value rumh_date_today(void){ return rumh_today(); }
static Value rumh_date_part2(int line,const char* part,Value v){
    struct tm tmv; rumh_parse_date(line,v,&tmv,NULL);
    if(!strcmp(part,"year"))return v_int(tmv.tm_year+1900);
    if(!strcmp(part,"month"))return v_int(tmv.tm_mon+1);
    if(!strcmp(part,"day"))return v_int(tmv.tm_mday);
    if(!strcmp(part,"hour"))return v_int(tmv.tm_hour);
    if(!strcmp(part,"minute"))return v_int(tmv.tm_min);
    return v_int(tmv.tm_sec);
}
static long long rumh_days_from_civil(int y,int m,int d){
    y-=m<=2; long long era=(y>=0?y:y-399)/400;
    unsigned yoe=(unsigned)(y-era*400);
    unsigned doy=(153*(m+(m>2?-3:9))+2)/5+d-1;
    unsigned doe=yoe*365+yoe/4-yoe/100+doy;
    return era*146097+(long long)doe-719468;
}
static Value rumh_date_diff_days(int line,Value a,Value b){
    struct tm ta,tb; rumh_parse_date(line,a,&ta,NULL);
    rumh_parse_date(line,b,&tb,NULL);
    long long da=rumh_days_from_civil(ta.tm_year+1900,ta.tm_mon+1,ta.tm_mday);
    long long db=rumh_days_from_civil(tb.tm_year+1900,tb.tm_mon+1,tb.tm_mday);
    return v_int(da-db);
}
static Value rumh_date_add_days(int line,Value v,Value n){
    struct tm tmv; int has_time=0; rumh_parse_date(line,v,&tmv,&has_time);
    tmv.tm_mday+=(int)as_double(n); tmv.tm_isdst=-1;
    if(mktime(&tmv)==(time_t)-1)rumh_error(line,"التاريخ الناتج خارج النطاق.");
    char buf[40];
    strftime(buf,sizeof buf,has_time?"%Y-%m-%d %H:%M:%S":"%Y-%m-%d",&tmv);
    return v_str(buf);
}
static Value rumh_date_format(int line,Value v,Value fmt){
    struct tm tmv; rumh_parse_date(line,v,&tmv,NULL);
    char* f=value_to_string(fmt); char buf[512];
    size_t r=strftime(buf,sizeof buf,f,&tmv); free(f);
    if(!r)rumh_error(line,"نمط تنسيق التاريخ ما صحيحش أو طويل بزاف.");
    return v_str(buf);
}
static Value rumh_date_weekday(int line,Value v){
    static const char* names[]={"الأحد","الاثنين","الثلاثاء","الأربعاء",
                                "الخميس","الجمعة","السبت"};
    struct tm tmv; rumh_parse_date(line,v,&tmv,NULL);
    return v_str(names[tmv.tm_wday]);
}

/* --- جداول CSV في مكتبة البيانات: قائمة بطاقات، القيم نصوص --- */
static Value rumh_csv_parse(int line,Value v){
    char* s=value_to_string(v);
    /* صفوف: كل صف قائمة نصوص مؤقتة */
    Value rows=rumh_list(line,0);
    const char* p=s;
    if(!strncmp(p,"\xef\xbb\xbf",3))p+=3; /* BOM */
    while(*p){
        Value row=rumh_list(line,0);
        for(;;){
            size_t cap=64,len=0; char* field=malloc(cap);
            if(*p=='"'){ p++;
                while(*p){ if(*p=='"'){ if(p[1]=='"'){p+=2;
                            if(len+1>=cap){cap*=2;field=realloc(field,cap);}
                            field[len++]='"'; }
                        else { p++; break; } }
                    else { if(len+1>=cap){cap*=2;field=realloc(field,cap);}
                        field[len++]=*p++; } }
                while(*p&&*p!=','&&*p!='\n'&&*p!='\r')p++;
            } else {
                while(*p&&*p!=','&&*p!='\n'&&*p!='\r'){
                    if(len+1>=cap){cap*=2;field=realloc(field,cap);}
                    field[len++]=*p++; }
            }
            field[len]=0;
            list_push(&row,v_str_own(field));
            if(*p==','){ p++; continue; }
            break;
        }
        if(*p=='\r')p++;
        if(*p=='\n')p++;
        /* تخطي الصفوف الفارغة تماماً */
        if(!(row.list->len==1&&row.list->items[0].s[0]==0))
            list_push(&rows,row);
    }
    free(s);
    if(rows.list->len==0)return rumh_list(line,0);
    Value header=rows.list->items[0];
    Value out=rumh_list(line,0);
    for(int i=1;i<rows.list->len;i++){
        Value card={0}; card.type=6; card.map=calloc(1,sizeof(Map));
        Value row=rows.list->items[i];
        for(int j=0;j<header.list->len;j++){
            Value val=j<row.list->len?row.list->items[j]:v_str("");
            map_set(card.map,header.list->items[j].s,val);
        }
        list_push(&out,card);
    }
    return out;
}
static void rumh_csv_field(char** buf,size_t* len,size_t* cap,const char* f){
    int quote=strpbrk(f,",\"\n\r")!=NULL;
    const char* parts[3]={quote?"\"":"",f,quote?"\"":""};
    for(int k=0;k<3;k++){
        for(const char* q=parts[k];*q;q++){
            if(*len+3>=*cap){*cap*=2;*buf=realloc(*buf,*cap);}
            (*buf)[(*len)++]=*q;
            if(k==1&&*q=='"')(*buf)[(*len)++]='"';
        }
    }
}
static Value rumh_csv_write(int line,Value v){
    if(v.type!=5)rumh_error(line,"نص_جدول خاصو قائمة بطاقات.");
    size_t cap=256,len=0; char* buf=malloc(cap); buf[0]=0;
    if(v.list->len==0){ free(buf); return v_str(""); }
    Value first=v.list->items[0];
    if(first.type!=6)rumh_error(line,"نص_جدول خاصو قائمة بطاقات.");
    /* الترويسات: مفاتيح أول بطاقة بترتيبها، ثم مفاتيح جديدة لاحقة */
    Value headers=rumh_list(line,0);
    for(int i=0;i<v.list->len;i++){
        Value card=v.list->items[i];
        if(card.type!=6)rumh_error(line,"نص_جدول خاصو قائمة بطاقات.");
        for(int j=0;j<card.map->len;j++){
            int seen=0;
            for(int k=0;k<headers.list->len;k++)
                if(!strcmp(headers.list->items[k].s,card.map->keys[j]))seen=1;
            if(!seen)list_push(&headers,v_str(card.map->keys[j]));
        }
    }
    for(int j=0;j<headers.list->len;j++){
        if(j){ if(len+2>=cap){cap*=2;buf=realloc(buf,cap);} buf[len++]=','; }
        rumh_csv_field(&buf,&len,&cap,headers.list->items[j].s);
    }
    if(len+2>=cap){cap*=2;buf=realloc(buf,cap);} buf[len++]='\n';
    for(int i=0;i<v.list->len;i++){
        Value card=v.list->items[i];
        for(int j=0;j<headers.list->len;j++){
            if(j){ if(len+2>=cap){cap*=2;buf=realloc(buf,cap);} buf[len++]=','; }
            Value val; char* text;
            if(map_get(card.map,headers.list->items[j].s,&val))
                text=value_to_string(val);
            else text=xstrdup("");
            rumh_csv_field(&buf,&len,&cap,text); free(text);
        }
        if(len+2>=cap){cap*=2;buf=realloc(buf,cap);} buf[len++]='\n';
    }
    buf[len]=0;
    return v_str_own(buf);
}

/* --- مكتبة المقابس: TCP خام، حاجب، بلا TLS --- */
static void rumh_sock_timeout(int fd){
    struct timeval tv; tv.tv_sec=10; tv.tv_usec=0;
    setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv);
    setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof tv);
}
static Value rumh_sock_connect(int line,Value host_v,Value port_v){
    char* host=value_to_string(host_v);
    char port[16]; snprintf(port,sizeof port,"%lld",(long long)as_double(port_v));
    struct addrinfo hints={0},*res=NULL,*ai;
    hints.ai_socktype=SOCK_STREAM; hints.ai_family=AF_UNSPEC;
    if(getaddrinfo(host,port,&hints,&res)!=0){
        char msg[512]; snprintf(msg,sizeof msg,
            "ما قدرتش نلقى المضيف «%s».",host); free(host);
        rumh_error(line,msg); }
    int fd=-1;
    for(ai=res;ai;ai=ai->ai_next){
        fd=socket(ai->ai_family,ai->ai_socktype,ai->ai_protocol);
        if(fd<0)continue;
        rumh_sock_timeout(fd);
        if(connect(fd,ai->ai_addr,ai->ai_addrlen)==0)break;
        close(fd); fd=-1;
    }
    freeaddrinfo(res); free(host);
    if(fd<0)rumh_error(line,"ما قدرتش نفتح الاتصال. واش الخادم خدام والمنفذ صحيح؟");
    return v_int(fd);
}
static Value rumh_sock_listen(int line,Value port_v){
    int port=(int)as_double(port_v);
    int fd=socket(AF_INET,SOCK_STREAM,0);
    if(fd<0)rumh_error(line,"ما قدرتش نصاوب مقبس الخادم.");
    int yes=1; setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&yes,sizeof yes);
    struct sockaddr_in addr={0};
    addr.sin_family=AF_INET; addr.sin_addr.s_addr=htonl(INADDR_ANY);
    addr.sin_port=htons((unsigned short)port);
    if(bind(fd,(struct sockaddr*)&addr,sizeof addr)!=0||listen(fd,16)!=0){
        close(fd);
        rumh_error(line,"ما قدرتش نسمع على هاد المنفذ. ربما مستعمل."); }
    return v_int(fd);
}
static Value rumh_sock_accept(int line,Value srv){
    int fd=accept((int)srv.i,NULL,NULL);
    if(fd<0)rumh_error(line,"فشل قبول الاتصال.");
    rumh_sock_timeout(fd);
    return v_int(fd);
}
static Value rumh_sock_send(int line,Value sock,Value data){
    char* s=value_to_string(data); size_t total=strlen(s),sent=0;
    while(sent<total){
        ssize_t r=send((int)sock.i,s+sent,total-sent,0);
        if(r<=0){ free(s); rumh_error(line,"فشل إرسال المعطيات في المقبس."); }
        sent+=(size_t)r;
    }
    free(s); return v_int((long long)sent);
}
static Value rumh_sock_recv(int line,Value sock,Value limit){
    long long cap=(long long)as_double(limit);
    if(cap<1)cap=4096;
    char* buf=malloc((size_t)cap+1);
    ssize_t r=recv((int)sock.i,buf,(size_t)cap,0);
    if(r<0){ free(buf);
        if(errno==EAGAIN||errno==EWOULDBLOCK)
            rumh_error(line,"سالا وقت انتظار المقبس (10 ثوانٍ) بلا معطيات.");
        rumh_error(line,"فشل استقبال المعطيات من المقبس."); }
    buf[r]=0;
    return v_str_own(buf); /* فارغ عند إغلاق الطرف الآخر */
}
static Value rumh_sock_close(Value sock){
    if(sock.type==2&&sock.i>=0)close((int)sock.i);
    return v_nil();
}

/* --- مكتبة المقابس الحية: عميل WebSocket (ws://) ---
   مصافحة HTTP مع تحقق Sec-WebSocket-Accept (SHA-1 + base64
   بتنفيذ خاص)، إطارات نصية مقنّعة كما يفرض البروتوكول على
   الزبون، تجميع الشظايا، رد ping بـpong، وإغلاق نظيف.
   wss:// (TLS) غير مدعوم بعد ويعطي خطأ عربياً واضحاً. */
static void rumh_sha1(const unsigned char* data,size_t len,
                      unsigned char out[20]){
    unsigned int h[5]={0x67452301u,0xEFCDAB89u,0x98BADCFEu,
                       0x10325476u,0xC3D2E1F0u};
    size_t total=((len+9+63)/64)*64;
    unsigned char* msg=calloc(1,total);
    memcpy(msg,data,len); msg[len]=0x80;
    unsigned long long bits=(unsigned long long)len*8;
    for(int i=0;i<8;i++)msg[total-1-i]=(unsigned char)(bits>>(8*i));
    for(size_t off=0;off<total;off+=64){
        unsigned int w[80];
        for(int i=0;i<16;i++)
            w[i]=((unsigned)msg[off+4*i]<<24)|((unsigned)msg[off+4*i+1]<<16)
                |((unsigned)msg[off+4*i+2]<<8)|msg[off+4*i+3];
        for(int i=16;i<80;i++){
            unsigned x=w[i-3]^w[i-8]^w[i-14]^w[i-16];
            w[i]=(x<<1)|(x>>31);
        }
        unsigned a=h[0],b=h[1],c=h[2],d=h[3],e=h[4];
        for(int i=0;i<80;i++){
            unsigned f,k;
            if(i<20){ f=(b&c)|(~b&d); k=0x5A827999u; }
            else if(i<40){ f=b^c^d; k=0x6ED9EBA1u; }
            else if(i<60){ f=(b&c)|(b&d)|(c&d); k=0x8F1BBCDCu; }
            else { f=b^c^d; k=0xCA62C1D6u; }
            unsigned tmp=((a<<5)|(a>>27))+f+e+k+w[i];
            e=d; d=c; c=(b<<30)|(b>>2); b=a; a=tmp;
        }
        h[0]+=a; h[1]+=b; h[2]+=c; h[3]+=d; h[4]+=e;
    }
    free(msg);
    for(int i=0;i<5;i++)for(int j=0;j<4;j++)
        out[4*i+j]=(unsigned char)(h[i]>>(24-8*j));
}
static char* rumh_b64(const unsigned char* data,size_t len){
    static const char* T=
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    char* out=malloc(((len+2)/3)*4+1); size_t o=0;
    for(size_t i=0;i<len;i+=3){
        int rem=(int)(len-i); if(rem>3)rem=3;
        unsigned v=(unsigned)data[i]<<16;
        if(rem>1)v|=(unsigned)data[i+1]<<8;
        if(rem>2)v|=data[i+2];
        out[o++]=T[(v>>18)&63]; out[o++]=T[(v>>12)&63];
        out[o++]=rem>1?T[(v>>6)&63]:'=';
        out[o++]=rem>2?T[v&63]:'=';
    }
    out[o]=0; return out;
}
static void rumh_random_bytes(unsigned char* buf,size_t n){
    FILE* f=fopen("/dev/urandom","rb");
    if(f){ size_t got=fread(buf,1,n,f); fclose(f);
        if(got==n)return; }
    srand((unsigned)(time(NULL)^getpid()));
    for(size_t i=0;i<n;i++)buf[i]=(unsigned char)rand();
}
typedef struct { int fd; unsigned char* buf; size_t len,cap,pos; } WsConn;
#define WS_MAX 64
static WsConn ws_conns[WS_MAX];
static WsConn* ws_find(int line,Value v){
    int fd=(int)v.i;
    for(int i=0;i<WS_MAX;i++)
        if(ws_conns[i].fd==fd&&fd>0)return &ws_conns[i];
    rumh_error(line,"هاد اتصال المقبس الحي ما مفتوحش أو تسدّ.");
    return NULL;
}
static int ws_fill(WsConn* c){
    if(c->pos>0){ memmove(c->buf,c->buf+c->pos,c->len-c->pos);
        c->len-=c->pos; c->pos=0; }
    if(c->len+4096>c->cap){
        c->cap=(c->len+4096)*2;
        c->buf=realloc(c->buf,c->cap);
    }
    ssize_t r=recv(c->fd,c->buf+c->len,c->cap-c->len,0);
    if(r<=0)return 0;
    c->len+=(size_t)r; return 1;
}
static int ws_read_exact(WsConn* c,unsigned char* dst,size_t n){
    size_t got=0;
    while(got<n){
        size_t avail=c->len-c->pos;
        if(avail){
            size_t take=avail<n-got?avail:n-got;
            memcpy(dst+got,c->buf+c->pos,take);
            c->pos+=take; got+=take;
        } else if(!ws_fill(c))return 0;
    }
    return 1;
}
static void ws_send_all(int line,int fd,const void* data,size_t n){
    const char* p=data; size_t sent=0;
    while(sent<n){
        ssize_t r=send(fd,p+sent,n-sent,0);
        if(r<=0)rumh_error(line,"فشل إرسال المعطيات في المقبس الحي.");
        sent+=(size_t)r;
    }
}
static void ws_send_frame(int line,int fd,int opcode,
                          const unsigned char* payload,size_t len){
    unsigned char head[14]; int hn=0;
    head[hn++]=(unsigned char)(0x80|opcode);
    if(len<126)head[hn++]=(unsigned char)(0x80|len);
    else if(len<=65535){ head[hn++]=0x80|126;
        head[hn++]=(unsigned char)(len>>8); head[hn++]=(unsigned char)len; }
    else { head[hn++]=0x80|127;
        for(int i=7;i>=0;i--)head[hn++]=(unsigned char)(len>>(8*i)); }
    unsigned char mask[4]; rumh_random_bytes(mask,4);
    memcpy(head+hn,mask,4); hn+=4;
    ws_send_all(line,fd,head,(size_t)hn);
    if(len){
        unsigned char* masked=malloc(len);
        for(size_t i=0;i<len;i++)masked[i]=payload[i]^mask[i%4];
        ws_send_all(line,fd,masked,len);
        free(masked);
    }
}
static Value rumh_ws_connect(int line,Value url_v){
    char* url=value_to_string(url_v);
    if(!strncmp(url,"wss://",6)){ free(url);
        rumh_error(line,"المقابس الحية المشفرة wss:// ما مدعوماش بعد: "
                        "استعمل ws://."); }
    if(strncmp(url,"ws://",5)){ free(url);
        rumh_error(line,"رابط المقبس الحي خاصو يبدأ بـws:// بحال "
                        "ws://127.0.0.1:9000/مسار."); }
    char* rest=url+5;
    char* slash=strchr(rest,'/');
    char* path=xstrdup(slash?slash:"/");
    char* authority=xstrdup(rest);
    if(slash)authority[slash-rest]=0;
    char host[512]; int port=80;
    if(authority[0]=='['){
        char* closeb=strchr(authority,']');
        if(!closeb||(size_t)(closeb-authority-1)>=sizeof host){
            free(url); free(path); free(authority);
            rumh_error(line,"رابط المقبس الحي ما صحيحش."); }
        memcpy(host,authority+1,(size_t)(closeb-authority-1));
        host[closeb-authority-1]=0;
        if(closeb[1]==':')port=atoi(closeb+2);
    } else {
        char* colon=strrchr(authority,':');
        if(colon){ *colon=0; port=atoi(colon+1); }
        snprintf(host,sizeof host,"%s",authority);
    }
    if(!host[0]||port<1||port>65535){ free(url); free(path); free(authority);
        rumh_error(line,"رابط المقبس الحي ما صحيحش: خاص مضيف ومنفذ."); }
    Value fd_v=rumh_sock_connect(line,v_str(host),v_int(port));
    int fd=(int)fd_v.i;
    unsigned char nonce[16]; rumh_random_bytes(nonce,16);
    char* key=rumh_b64(nonce,16);
    char req[4096];
    int rn=snprintf(req,sizeof req,
        "GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n"
        "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n",path,host,port,key);
    free(url); free(path); free(authority);
    if(rn<0||rn>=(int)sizeof req){ close(fd); free(key);
        rumh_error(line,"رابط المقبس الحي طويل بزاف."); }
    ws_send_all(line,fd,req,(size_t)rn);
    WsConn* conn=NULL;
    for(int i=0;i<WS_MAX;i++)if(!ws_conns[i].fd){ conn=&ws_conns[i]; break; }
    if(!conn){ close(fd); free(key);
        rumh_error(line,"فتحتي مقابس حية كثيرة بزاف (الحد 64)."); }
    conn->fd=fd; conn->buf=NULL; conn->len=conn->cap=conn->pos=0;
    /* قراءة ترويسات الرد حتى سطر فارغ، والباقي يبقى في المخزن */
    size_t hcap=8192,hlen=0; char* head=malloc(hcap);
    int done=0;
    while(!done){
        if(conn->len==conn->pos&&!ws_fill(conn))break;
        while(conn->pos<conn->len){
            if(hlen+2>=hcap){ hcap*=2; head=realloc(head,hcap); }
            head[hlen++]=(char)conn->buf[conn->pos++];
            if(hlen>=4&&!memcmp(head+hlen-4,"\r\n\r\n",4)){ done=1; break; }
            if(hlen>65536)break;
        }
        if(hlen>65536)break;
    }
    head[hlen]=0;
    char accept_src[256];
    snprintf(accept_src,sizeof accept_src,
             "%s258EAFA5-E914-47DA-95CA-C5AB0DC85B11",key);
    unsigned char digest[20];
    rumh_sha1((unsigned char*)accept_src,strlen(accept_src),digest);
    char* expected=rumh_b64(digest,20);
    int ok=done&&strstr(head," 101")!=NULL&&strstr(head,expected)!=NULL;
    free(head); free(key); free(expected);
    if(!ok){ close(fd); free(conn->buf); conn->fd=0; conn->buf=NULL;
        conn->len=conn->cap=conn->pos=0;
        rumh_error(line,"المصافحة مع خادم المقبس الحي فشلات: "
                        "تأكد أنه خادم WebSocket."); }
    return v_int(fd);
}
static Value rumh_ws_send(int line,Value sock,Value data){
    WsConn* c=ws_find(line,sock);
    char* s=value_to_string(data);
    ws_send_frame(line,c->fd,1,(unsigned char*)s,strlen(s));
    long long n=(long long)strlen(s); free(s);
    return v_int(n);
}
static Value rumh_ws_recv(int line,Value sock){
    WsConn* c=ws_find(line,sock);
    size_t cap=4096,len=0; char* msg=malloc(cap);
    for(;;){
        unsigned char h[2];
        if(!ws_read_exact(c,h,2)){ free(msg); return v_str(""); }
        int fin=(h[0]&0x80)!=0, opcode=h[0]&0x0F;
        int masked=(h[1]&0x80)!=0;
        unsigned long long plen=h[1]&0x7F;
        if(plen==126){ unsigned char e[2];
            if(!ws_read_exact(c,e,2)){ free(msg); return v_str(""); }
            plen=((unsigned)e[0]<<8)|e[1]; }
        else if(plen==127){ unsigned char e[8];
            if(!ws_read_exact(c,e,8)){ free(msg); return v_str(""); }
            plen=0; for(int i=0;i<8;i++)plen=(plen<<8)|e[i]; }
        if(plen>16*1024*1024){ free(msg);
            rumh_error(line,"رسالة المقبس الحي كبيرة بزاف (الحد 16MB)."); }
        unsigned char mask[4]={0,0,0,0};
        if(masked&&!ws_read_exact(c,mask,4)){ free(msg); return v_str(""); }
        unsigned char* payload=malloc(plen?plen:1);
        if(plen&&!ws_read_exact(c,payload,(size_t)plen)){
            free(payload); free(msg); return v_str(""); }
        if(masked)for(unsigned long long i=0;i<plen;i++)
            payload[i]^=mask[i%4];
        if(opcode==9){ /* ping -> pong */
            ws_send_frame(line,c->fd,10,payload,(size_t)plen);
            free(payload); continue; }
        if(opcode==10){ free(payload); continue; } /* pong */
        if(opcode==8){ /* close */
            ws_send_frame(line,c->fd,8,NULL,0);
            free(payload); free(msg); return v_str(""); }
        if(opcode==1||opcode==2||opcode==0){
            if(len+plen+1>cap){ while(len+plen+1>cap)cap*=2;
                msg=realloc(msg,cap); }
            memcpy(msg+len,payload,(size_t)plen); len+=(size_t)plen;
            free(payload);
            if(fin){ msg[len]=0; return v_str_own(msg); }
            continue;
        }
        free(payload);
        free(msg);
        rumh_error(line,"إطار مقبس حي غير معروف من الخادم.");
    }
}
static Value rumh_ws_close(Value sock){
    int fd=(int)sock.i;
    for(int i=0;i<WS_MAX;i++)if(ws_conns[i].fd==fd&&fd>0){
        ws_send_frame(0,fd,8,NULL,0);
        close(fd); free(ws_conns[i].buf);
        ws_conns[i].fd=0; ws_conns[i].buf=NULL;
        ws_conns[i].len=ws_conns[i].cap=ws_conns[i].pos=0;
        return v_nil();
    }
    if(sock.type==2&&fd>=0)close(fd);
    return v_nil();
}

/* --- XML في مكتبة البيانات: حلّل_XML / نص_XML ---
   البطاقة: الوسم، الخصائص (بطاقة)، النص، الأبناء (قائمة بطاقات).
   المحلل يقبل إعلان <?xml?> والتعليقات وDOCTYPE وCDATA
   والكيانات &amp; &lt; &gt; &quot; &apos; &#رقم; والوسوم
   ذاتية الإغلاق. النص حول الأبناء يُقصّ من أطرافه. */
typedef struct { const char* p; int line; } XmlP;
static void xml_skip_ws(XmlP* x){
    while(*x->p==' '||*x->p=='\t'||*x->p=='\n'||*x->p=='\r')x->p++;
}
static void xml_buf_put(char** buf,size_t* len,size_t* cap,
                        const char* s,size_t n){
    if(*len+n+1>*cap){ while(*len+n+1>*cap)*cap*=2;
        *buf=realloc(*buf,*cap); }
    memcpy(*buf+*len,s,n); *len+=n; (*buf)[*len]=0;
}
static void xml_put_utf8(char** buf,size_t* len,size_t* cap,
                         unsigned cp){
    char tmp[4]; int n=0;
    if(cp<0x80)tmp[n++]=(char)cp;
    else if(cp<0x800){ tmp[n++]=(char)(0xC0|(cp>>6));
        tmp[n++]=(char)(0x80|(cp&63)); }
    else if(cp<0x10000){ tmp[n++]=(char)(0xE0|(cp>>12));
        tmp[n++]=(char)(0x80|((cp>>6)&63)); tmp[n++]=(char)(0x80|(cp&63)); }
    else { tmp[n++]=(char)(0xF0|(cp>>18));
        tmp[n++]=(char)(0x80|((cp>>12)&63));
        tmp[n++]=(char)(0x80|((cp>>6)&63)); tmp[n++]=(char)(0x80|(cp&63)); }
    xml_buf_put(buf,len,cap,tmp,(size_t)n);
}
static char* xml_decode(XmlP* x,const char* s,size_t n){
    size_t cap=n+16,len=0; char* buf=malloc(cap); buf[0]=0;
    size_t i=0;
    while(i<n){
        if(s[i]=='&'){
            size_t j=i+1; while(j<n&&s[j]!=';'&&j-i<12)j++;
            if(j<n&&s[j]==';'){
                char ent[16]; size_t en=j-i-1;
                memcpy(ent,s+i+1,en); ent[en]=0;
                const char* rep=NULL;
                if(!strcmp(ent,"amp"))rep="&";
                else if(!strcmp(ent,"lt"))rep="<";
                else if(!strcmp(ent,"gt"))rep=">";
                else if(!strcmp(ent,"quot"))rep="\"";
                else if(!strcmp(ent,"apos"))rep="'";
                if(rep){ xml_buf_put(&buf,&len,&cap,rep,1); i=j+1; continue; }
                if(ent[0]=='#'){
                    unsigned cp=(unsigned)strtoul(
                        ent+1+(ent[1]=='x'||ent[1]=='X'),
                        NULL,(ent[1]=='x'||ent[1]=='X')?16:10);
                    if(cp){ xml_put_utf8(&buf,&len,&cap,cp);
                        i=j+1; continue; }
                }
                free(buf);
                rumh_error(x->line,"كيان XML غير معروف في النص.");
            }
        }
        xml_buf_put(&buf,&len,&cap,s+i,1); i++;
    }
    return buf;
}
static int xml_name_char(unsigned char ch){
    return ch>=0x80||isalnum(ch)||ch=='_'||ch=='-'||ch=='.'||ch==':';
}
static char* xml_read_name(XmlP* x){
    const char* start=x->p;
    while(xml_name_char((unsigned char)*x->p))x->p++;
    if(x->p==start)rumh_error(x->line,"XML ما صحيحش: كنتسنى اسم وسم.");
    size_t n=(size_t)(x->p-start);
    char* name=malloc(n+1); memcpy(name,start,n); name[n]=0;
    return name;
}
static void xml_skip_misc(XmlP* x){
    for(;;){
        xml_skip_ws(x);
        if(!strncmp(x->p,"<?",2)){
            const char* end=strstr(x->p,"?>");
            if(!end)rumh_error(x->line,"XML ما صحيحش: إعلان ما تسدّش.");
            x->p=end+2; continue;
        }
        if(!strncmp(x->p,"<!--",4)){
            const char* end=strstr(x->p,"-->");
            if(!end)rumh_error(x->line,"XML ما صحيحش: تعليق ما تسدّش.");
            x->p=end+3; continue;
        }
        if(!strncmp(x->p,"<!DOCTYPE",9)||!strncmp(x->p,"<!doctype",9)){
            int depth=0;
            while(*x->p){
                if(*x->p=='[')depth++;
                else if(*x->p==']')depth--;
                else if(*x->p=='>'&&depth<=0){ x->p++; break; }
                x->p++;
            }
            continue;
        }
        break;
    }
}
static Value xml_parse_element(XmlP* x,int depth){
    if(depth>256)rumh_error(x->line,"XML متداخل بزاف (الحد 256).");
    if(*x->p!='<')rumh_error(x->line,"XML ما صحيحش: كنتسنى «<».");
    x->p++;
    char* tag=xml_read_name(x);
    Value card={0}; card.type=6; card.map=calloc(1,sizeof(Map));
    Value attrs={0}; attrs.type=6; attrs.map=calloc(1,sizeof(Map));
    Value children=rumh_list(x->line,0);
    size_t tcap=64,tlen=0; char* text=malloc(tcap); text[0]=0;
    for(;;){
        xml_skip_ws(x);
        if(!strncmp(x->p,"/>",2)){ x->p+=2; goto done; }
        if(*x->p=='>'){ x->p++; break; }
        if(!*x->p){ free(tag);
            rumh_error(x->line,"XML ما صحيحش: وسم ما تسدّش."); }
        char* aname=xml_read_name(x);
        xml_skip_ws(x);
        if(*x->p!='='){ free(tag); free(aname);
            rumh_error(x->line,"XML ما صحيحش: خاصية بلا «=»."); }
        x->p++; xml_skip_ws(x);
        char quote=*x->p;
        if(quote!='"'&&quote!='\''){ free(tag); free(aname);
            rumh_error(x->line,"XML ما صحيحش: قيمة خاصية بلا اقتباس."); }
        x->p++;
        const char* vstart=x->p;
        while(*x->p&&*x->p!=quote)x->p++;
        if(!*x->p){ free(tag); free(aname);
            rumh_error(x->line,"XML ما صحيحش: اقتباس ما تسدّش."); }
        char* aval=xml_decode(x,vstart,(size_t)(x->p-vstart));
        x->p++;
        map_set(attrs.map,aname,v_str_own(aval));
        free(aname);
    }
    for(;;){
        if(!*x->p){ free(tag);
            rumh_error(x->line,"XML ما صحيحش: عنصر ما تسدّش."); }
        if(!strncmp(x->p,"</",2)){
            x->p+=2;
            char* close_name=xml_read_name(x);
            xml_skip_ws(x);
            if(*x->p!='>'||strcmp(close_name,tag)){
                char msg[512];
                snprintf(msg,sizeof msg,
                    "XML ما صحيحش: إغلاق «%s» ما كيطابقش «%s».",
                    close_name,tag);
                free(close_name); free(tag);
                rumh_error(x->line,msg);
            }
            free(close_name); x->p++; break;
        }
        if(!strncmp(x->p,"<!--",4)||!strncmp(x->p,"<?",2)){
            xml_skip_misc(x); continue;
        }
        if(!strncmp(x->p,"<![CDATA[",9)){
            x->p+=9;
            const char* end=strstr(x->p,"]]>");
            if(!end){ free(tag);
                rumh_error(x->line,"XML ما صحيحش: CDATA ما تسدّش."); }
            xml_buf_put(&text,&tlen,&tcap,x->p,(size_t)(end-x->p));
            x->p=end+3; continue;
        }
        if(*x->p=='<'){
            list_push(&children,xml_parse_element(x,depth+1));
            continue;
        }
        const char* tstart=x->p;
        while(*x->p&&*x->p!='<')x->p++;
        char* chunk=xml_decode(x,tstart,(size_t)(x->p-tstart));
        xml_buf_put(&text,&tlen,&tcap,chunk,strlen(chunk));
        free(chunk);
    }
done:;
    /* قصّ أطراف النص */
    while(tlen&&(text[tlen-1]==' '||text[tlen-1]=='\t'
                 ||text[tlen-1]=='\n'||text[tlen-1]=='\r'))
        text[--tlen]=0;
    size_t lead=0;
    while(text[lead]==' '||text[lead]=='\t'
          ||text[lead]=='\n'||text[lead]=='\r')lead++;
    map_set(card.map,"الوسم",v_str(tag));
    map_set(card.map,"الخصائص",attrs);
    map_set(card.map,"النص",v_str(text+lead));
    map_set(card.map,"الأبناء",children);
    free(tag); free(text);
    return card;
}
static Value rumh_xml_parse(int line,Value v){
    char* s=value_to_string(v);
    XmlP x={s,line};
    if(!strncmp(x.p,"\xEF\xBB\xBF",3))x.p+=3;
    xml_skip_misc(&x);
    if(*x.p!='<'){ free(s);
        rumh_error(line,"XML ما صحيحش: ما كاين حتى عنصر جذر."); }
    Value root=xml_parse_element(&x,0);
    xml_skip_misc(&x);
    if(*x.p){ free(s);
        rumh_error(line,"XML ما صحيحش: معطيات زائدة بعد الجذر."); }
    free(s);
    return root;
}
static void xml_escape_into(char** buf,size_t* len,size_t* cap,
                            const char* s,int attr){
    for(const char* p=s;*p;p++){
        const char* rep=NULL;
        if(*p=='&')rep="&amp;";
        else if(*p=='<')rep="&lt;";
        else if(*p=='>')rep="&gt;";
        else if(attr&&*p=='"')rep="&quot;";
        if(rep)xml_buf_put(buf,len,cap,rep,strlen(rep));
        else xml_buf_put(buf,len,cap,p,1);
    }
}
static void xml_write_into(int line,Value v,char** buf,
                           size_t* len,size_t* cap,int depth){
    if(depth>256)rumh_error(line,"بطاقة XML متداخلة بزاف (الحد 256).");
    if(v.type!=6&&v.type!=7)
        rumh_error(line,"نص_XML خاصو بطاقة فيها الوسم.");
    Value tag_v;
    if(!map_get(v.map,"الوسم",&tag_v))
        rumh_error(line,"نص_XML خاصو بطاقة فيها الوسم.");
    char* tag=value_to_string(tag_v);
    if(!tag[0]){ free(tag);
        rumh_error(line,"وسم XML خاوي."); }
    xml_buf_put(buf,len,cap,"<",1);
    xml_buf_put(buf,len,cap,tag,strlen(tag));
    Value attrs;
    if(map_get(v.map,"الخصائص",&attrs)
       &&(attrs.type==6||attrs.type==7)){
        for(int i=0;i<attrs.map->len;i++){
            xml_buf_put(buf,len,cap," ",1);
            xml_buf_put(buf,len,cap,attrs.map->keys[i],
                        strlen(attrs.map->keys[i]));
            xml_buf_put(buf,len,cap,"=\"",2);
            char* aval=value_to_string(attrs.map->vals[i]);
            xml_escape_into(buf,len,cap,aval,1);
            free(aval);
            xml_buf_put(buf,len,cap,"\"",1);
        }
    }
    Value text_v,children;
    char* text=NULL;
    if(map_get(v.map,"النص",&text_v)&&text_v.type!=0)
        text=value_to_string(text_v);
    int has_children=map_get(v.map,"الأبناء",&children)
        &&children.type==5&&children.list->len>0;
    if(!has_children&&(!text||!text[0])){
        xml_buf_put(buf,len,cap,"/>",2);
        free(tag); free(text); return;
    }
    xml_buf_put(buf,len,cap,">",1);
    if(text&&text[0])xml_escape_into(buf,len,cap,text,0);
    if(has_children)
        for(int i=0;i<children.list->len;i++)
            xml_write_into(line,children.list->items[i],
                           buf,len,cap,depth+1);
    xml_buf_put(buf,len,cap,"</",2);
    xml_buf_put(buf,len,cap,tag,strlen(tag));
    xml_buf_put(buf,len,cap,">",1);
    free(tag); free(text);
}
static Value rumh_xml_write(int line,Value v){
    size_t cap=256,len=0; char* buf=malloc(cap); buf[0]=0;
    xml_write_into(line,v,&buf,&len,&cap,0);
    return v_str_own(buf);
}
/* --- مطابقة الأنماط: مساعدات شرط النمط --- */
static int rumh_is_list_len(Value v,int n){
    return v.type==5&&v.list->len==n;
}
static int rumh_has_field(Value v,const char* field){
    if(v.type!=6&&v.type!=7)return 0;
    Value t; return rumh_map_get_field(v.map,field,&t);
}
/* --- مكتبة الربط: نداء دوال C من مكتبات مشتركة بـdlopen ---
   توقيعات محدودة ومقصودة (بلا libffi): ناد_عشري حتى 4 وسائط
   عشرية ويرجع عشرياً، ناد_صحيح حتى 4 وسائط صحيحة ويرجع
   صحيحاً، ناد_نصي وسيط نصي واحد ويرجع صحيحاً. توقيع آخر
   (مؤشرات، بنى، نص يرجع) غير مدعوم ويعطي سلوكاً غير معرّف
   إن استُعمل — المسؤولية على البرنامج كما في C نفسه. */
#define FFI_MAX 64
static void* ffi_handles[FFI_MAX];
static Value rumh_ffi_open(int line,Value path_v){
    if(is_static_executable())
        rumh_error(line,"الربط ما خدامش في ملف تنفيذي ثابت: خاصو dlopen.");
    char* path=value_to_string(path_v);
    dlerror();
    void* h=dlopen(path,RTLD_NOW|RTLD_GLOBAL);
    if(!h){ const char* e=dlerror();
        char msg[1024]; snprintf(msg,sizeof msg,
            "ما قدرتش نفتح المكتبة «%s»: %s",path,e?e:"سبب مجهول");
        free(path); rumh_error(line,msg); }
    free(path);
    for(int i=0;i<FFI_MAX;i++) if(!ffi_handles[i]){
        ffi_handles[i]=h; return v_int(i+1); }
    rumh_error(line,"فتحتي مكتبات كثيرة بزاف (الحد 64).");
    return v_nil();
}
static void* ffi_lookup(int line,Value handle_v,Value name_v){
    long long id=(long long)as_double(handle_v);
    if(id<1||id>FFI_MAX||!ffi_handles[id-1])
        rumh_error(line,"هاد مقبض المكتبة ما مفتوحش أو تسدّ.");
    char* name=value_to_string(name_v);
    dlerror();
    void* fn=dlsym(ffi_handles[id-1],name);
    if(!fn){ const char* e=dlerror();
        char msg[1024]; snprintf(msg,sizeof msg,
            "ما لقيتش الدالة «%s» في المكتبة: %s",name,e?e:"سبب مجهول");
        free(name); rumh_error(line,msg); }
    free(name);
    return fn;
}
static Value rumh_ffi_call_double(int line,Value handle_v,Value name_v,
                                  int nargs,...){
    if(nargs<0||nargs>4)
        rumh_error(line,"ناد_عشري كيستقبل حتى 4 وسائط عشرية.");
    double a[4]={0,0,0,0};
    va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs;i++)a[i]=as_double(va_arg(ap,Value));
    va_end(ap);
    void* fn=ffi_lookup(line,handle_v,name_v);
    double r;
    switch(nargs){
    case 0: r=((double(*)(void))fn)(); break;
    case 1: r=((double(*)(double))fn)(a[0]); break;
    case 2: r=((double(*)(double,double))fn)(a[0],a[1]); break;
    case 3: r=((double(*)(double,double,double))fn)(a[0],a[1],a[2]); break;
    default: r=((double(*)(double,double,double,double))fn)
                 (a[0],a[1],a[2],a[3]); break;
    }
    return v_double(r);
}
static Value rumh_ffi_call_int(int line,Value handle_v,Value name_v,
                               int nargs,...){
    if(nargs<0||nargs>4)
        rumh_error(line,"ناد_صحيح كيستقبل حتى 4 وسائط صحيحة.");
    long long a[4]={0,0,0,0};
    va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs;i++)a[i]=(long long)as_double(va_arg(ap,Value));
    va_end(ap);
    void* fn=ffi_lookup(line,handle_v,name_v);
    long long r;
    switch(nargs){
    case 0: r=((long long(*)(void))fn)(); break;
    case 1: r=((long long(*)(long long))fn)(a[0]); break;
    case 2: r=((long long(*)(long long,long long))fn)(a[0],a[1]); break;
    case 3: r=((long long(*)(long long,long long,long long))fn)
                (a[0],a[1],a[2]); break;
    default: r=((long long(*)(long long,long long,long long,long long))fn)
                 (a[0],a[1],a[2],a[3]); break;
    }
    return v_int(r);
}
static Value rumh_ffi_call_str(int line,Value handle_v,Value name_v,
                               Value text_v){
    void* fn=ffi_lookup(line,handle_v,name_v);
    char* text=value_to_string(text_v);
    long long r=((long long(*)(const char*))fn)(text);
    free(text);
    return v_int(r);
}
static Value rumh_ffi_close(Value handle_v){
    long long id=(long long)as_double(handle_v);
    if(id>=1&&id<=FFI_MAX&&ffi_handles[id-1]){
        dlclose(ffi_handles[id-1]); ffi_handles[id-1]=NULL; }
    return v_nil();
}
static Value rumh_getenv(Value v){
    char* s=value_to_string(v); const char* r=getenv(s); free(s);
    return r?v_str(r):v_nil();
}

/* --- التخزين: SQLite بـdlopen إن وُجد، وإلا ملف مفتاح/قيمة --- */
typedef struct sqlite3 sqlite3; typedef struct sqlite3_stmt sqlite3_stmt;
static void* sqlite_lib; static int sqlite_tried;
static int (*p_sqlite3_open)(const char*,sqlite3**);
static int (*p_sqlite3_prepare)(sqlite3*,const char*,int,sqlite3_stmt**,const char**);
static int (*p_sqlite3_bind_text)(sqlite3_stmt*,int,const char*,int,void(*)(void*));
static int (*p_sqlite3_step)(sqlite3_stmt*);
static const unsigned char* (*p_sqlite3_column_text)(sqlite3_stmt*,int);
static int (*p_sqlite3_finalize)(sqlite3_stmt*);
static int (*p_sqlite3_close)(sqlite3*);
static int (*p_sqlite3_bind_int64)(sqlite3_stmt*,int,long long);
static int (*p_sqlite3_bind_double)(sqlite3_stmt*,int,double);
static int (*p_sqlite3_bind_null)(sqlite3_stmt*,int);
static int (*p_sqlite3_column_count)(sqlite3_stmt*);
static const char* (*p_sqlite3_column_name)(sqlite3_stmt*,int);
static int (*p_sqlite3_column_type)(sqlite3_stmt*,int);
static long long (*p_sqlite3_column_int64)(sqlite3_stmt*,int);
static double (*p_sqlite3_column_double)(sqlite3_stmt*,int);
static const char* (*p_sqlite3_errmsg)(sqlite3*);
static int (*p_sqlite3_changes)(sqlite3*);
static int sqlite_load(void){
    if(sqlite_tried) return sqlite_lib!=NULL;
    sqlite_tried=1;
    if(getenv("RUMH_NO_SQLITE")) return 0;
    sqlite_lib=dlopen("libsqlite3.so.0",RTLD_NOW);
    if(!sqlite_lib) sqlite_lib=dlopen("libsqlite3.so",RTLD_NOW);
    if(!sqlite_lib) return 0;
    p_sqlite3_open=dlsym(sqlite_lib,"sqlite3_open");
    p_sqlite3_prepare=dlsym(sqlite_lib,"sqlite3_prepare_v2");
    p_sqlite3_bind_text=dlsym(sqlite_lib,"sqlite3_bind_text");
    p_sqlite3_step=dlsym(sqlite_lib,"sqlite3_step");
    p_sqlite3_column_text=dlsym(sqlite_lib,"sqlite3_column_text");
    p_sqlite3_finalize=dlsym(sqlite_lib,"sqlite3_finalize");
    p_sqlite3_close=dlsym(sqlite_lib,"sqlite3_close");
    p_sqlite3_bind_int64=dlsym(sqlite_lib,"sqlite3_bind_int64");
    p_sqlite3_bind_double=dlsym(sqlite_lib,"sqlite3_bind_double");
    p_sqlite3_bind_null=dlsym(sqlite_lib,"sqlite3_bind_null");
    p_sqlite3_column_count=dlsym(sqlite_lib,"sqlite3_column_count");
    p_sqlite3_column_name=dlsym(sqlite_lib,"sqlite3_column_name");
    p_sqlite3_column_type=dlsym(sqlite_lib,"sqlite3_column_type");
    p_sqlite3_column_int64=dlsym(sqlite_lib,"sqlite3_column_int64");
    p_sqlite3_column_double=dlsym(sqlite_lib,"sqlite3_column_double");
    p_sqlite3_errmsg=dlsym(sqlite_lib,"sqlite3_errmsg");
    p_sqlite3_changes=dlsym(sqlite_lib,"sqlite3_changes");
    if(!p_sqlite3_open||!p_sqlite3_prepare||!p_sqlite3_bind_text||!p_sqlite3_step
       ||!p_sqlite3_column_text||!p_sqlite3_finalize||!p_sqlite3_close
       ||!p_sqlite3_bind_int64||!p_sqlite3_bind_double||!p_sqlite3_bind_null
       ||!p_sqlite3_column_count||!p_sqlite3_column_name
       ||!p_sqlite3_column_type||!p_sqlite3_column_int64
       ||!p_sqlite3_column_double||!p_sqlite3_errmsg||!p_sqlite3_changes){
        sqlite_lib=NULL; return 0; }
    return 1;
}
static const char* rumh_db_path(void){
    const char* p=getenv("RUMH_DB"); return p&&*p?p:"rumh.db";
}
static void kv_escape(FILE* f,const char* s){
    for(;*s;s++){ if(*s=='\\')fputs("\\\\",f); else if(*s=='\t')fputs("\\t",f);
        else if(*s=='\n')fputs("\\n",f); else fputc(*s,f); }
}
static char* kv_unescape(const char* s){
    char* out=malloc(strlen(s)+1); size_t o=0;
    for(size_t i=0;s[i];i++){ if(s[i]=='\\'&&s[i+1]){ i++;
        out[o++]= s[i]=='t'?'\t':s[i]=='n'?'\n':s[i]; } else out[o++]=s[i]; }
    out[o]=0; return out;
}
/* ملف بديل: rumh.kv بجانب rumh.db (سطر لكل مفتاح: مفتاح<TAB>قيمة مهربّة) */
static void kv_store(int line,const char* key,const char* val){
    const char* path="rumh.kv";
    Map m={0};
    FILE* f=fopen(path,"r");
    if(f){ char* ln=NULL; size_t cap=0; ssize_t n;
        while((n=getline(&ln,&cap,f))>0){
            while(n&&(ln[n-1]=='\n'||ln[n-1]=='\r'))ln[--n]=0;
            char* tab=strchr(ln,'\t'); if(!tab)continue; *tab=0;
            char* k=kv_unescape(ln); char* v=kv_unescape(tab+1);
            map_set(&m,k,v_str(v)); free(k); free(v); }
        free(ln); fclose(f); }
    map_set(&m,key,v_str(val));
    FILE* out=fopen("rumh.kv.tmp","w");
    if(!out) rumh_error(line,"ما قدرتش نكتب في ملف التخزين.");
    for(int i=0;i<m.len;i++){ kv_escape(out,m.keys[i]); fputc('\t',out);
        kv_escape(out,m.vals[i].s); fputc('\n',out); }
    fclose(out);
    if(rename("rumh.kv.tmp",path)!=0) rumh_error(line,"ما قدرتش نحفظ التخزين.");
}
static Value kv_stored(const char* key){
    FILE* f=fopen("rumh.kv","r"); if(!f) return v_nil();
    char* ln=NULL; size_t cap=0; ssize_t n; Value r=v_nil();
    while((n=getline(&ln,&cap,f))>0){
        while(n&&(ln[n-1]=='\n'||ln[n-1]=='\r'))ln[--n]=0;
        char* tab=strchr(ln,'\t'); if(!tab)continue; *tab=0;
        char* k=kv_unescape(ln);
        if(!strcmp(k,key)){ r=v_str_own(kv_unescape(tab+1)); free(k); break; }
        free(k); }
    free(ln); fclose(f); return r;
}
static void rumh_store(int line,const char* key,Value v){
    char* val=value_to_string(v);
    if(sqlite_load()){
        sqlite3* db=NULL;
        if(p_sqlite3_open(rumh_db_path(),&db)!=0||!db)
            rumh_error(line,"ما قدرتش نفتح قاعدة التخزين.");
        sqlite3_stmt* st=NULL;
        p_sqlite3_prepare(db,"CREATE TABLE IF NOT EXISTS rumh (k TEXT PRIMARY KEY, v TEXT)",-1,&st,NULL);
        p_sqlite3_step(st); p_sqlite3_finalize(st);
        p_sqlite3_prepare(db,"INSERT OR REPLACE INTO rumh VALUES (?,?)",-1,&st,NULL);
        p_sqlite3_bind_text(st,1,key,-1,(void(*)(void*))-1);
        p_sqlite3_bind_text(st,2,val,-1,(void(*)(void*))-1);
        int rc=p_sqlite3_step(st); p_sqlite3_finalize(st); p_sqlite3_close(db);
        free(val);
        if(rc!=101&&rc!=100) rumh_error(line,"ما قدرتش نخزّن القيمة.");
        return;
    }
    kv_store(line,key,val); free(val);
}
static Value rumh_stored(int line,const char* key){
    (void)line;
    if(sqlite_load()){
        sqlite3* db=NULL;
        if(p_sqlite3_open(rumh_db_path(),&db)!=0||!db) return v_nil();
        sqlite3_stmt* st=NULL;
        p_sqlite3_prepare(db,"CREATE TABLE IF NOT EXISTS rumh (k TEXT PRIMARY KEY, v TEXT)",-1,&st,NULL);
        p_sqlite3_step(st); p_sqlite3_finalize(st);
        p_sqlite3_prepare(db,"SELECT v FROM rumh WHERE k=?",-1,&st,NULL);
        p_sqlite3_bind_text(st,1,key,-1,(void(*)(void*))-1);
        Value r=v_nil();
        if(p_sqlite3_step(st)==100){
            const unsigned char* t=p_sqlite3_column_text(st,0);
            if(t) r=v_str((const char*)t);
        }
        p_sqlite3_finalize(st); p_sqlite3_close(db);
        return r;
    }
    return kv_stored(key);
}


/* --- مكتبة القاعدة: SQLite كاملة بـdlopen ---
   افتح من القاعدة عند «ملف.db» / نفّذ عند ق و «SQL» و وسائط ?
   استعلم عند ق و «SELECT» و وسائط — قائمة بطاقات بأنواع SQLite.
   الوسائط تُربط (bind) لا تُدمج في النص، فالحقن مستحيل بها. */
#define DB_MAX 64
static sqlite3* db_handles[DB_MAX];
static void db_require(int line){
    if(!sqlite_load())
        rumh_error(line,"مكتبة القاعدة خاصها libsqlite3 وما لقيناهاش في هاد الجهاز.");
}
static sqlite3* db_lookup(int line,Value h){
    long long id=is_num(h)?(long long)as_double(h):0;
    if(id<1||id>DB_MAX||!db_handles[id-1])
        rumh_error(line,"هاد مقبض القاعدة ما مفتوحش أو تسدّ.");
    return db_handles[id-1];
}
static void db_fail(int line,sqlite3* db){
    char buf[1024]; snprintf(buf,sizeof buf,"خطأ في القاعدة: %s",
        db&&p_sqlite3_errmsg?p_sqlite3_errmsg(db):"سبب مجهول");
    rumh_error(line,buf);
}
static Value rumh_db_open(int line,Value path_v){
    db_require(line);
    char* path=value_to_string(path_v);
    sqlite3* db=NULL;
    int rc=p_sqlite3_open(path,&db); free(path);
    if(rc!=0||!db){ if(db)p_sqlite3_close(db);
        rumh_error(line,"ما قدرتش نفتح قاعدة البيانات. تأكد من المسار."); }
    for(int i=0;i<DB_MAX;i++) if(!db_handles[i]){
        db_handles[i]=db; return v_int(i+1); }
    p_sqlite3_close(db);
    rumh_error(line,"فتحتي قواعد بزاف في نفس الوقت."); return v_nil();
}
static Value rumh_db_close(Value h){
    long long id=is_num(h)?(long long)as_double(h):0;
    if(id>=1&&id<=DB_MAX&&db_handles[id-1]){
        p_sqlite3_close(db_handles[id-1]); db_handles[id-1]=NULL; }
    return v_nil();
}
static void db_bind(int line,sqlite3_stmt* st,Value* params,int n){
    for(int i=0;i<n;i++){ Value v=params[i]; int rc;
        if(v.type==0) rc=p_sqlite3_bind_null(st,i+1);
        else if(v.type==1||v.type==2) rc=p_sqlite3_bind_int64(st,i+1,v.i);
        else if(v.type==3) rc=p_sqlite3_bind_double(st,i+1,v.d);
        else { char* t=value_to_string(v);
            rc=p_sqlite3_bind_text(st,i+1,t,-1,(void(*)(void*))-1);
            free(t); }
        if(rc!=0) rumh_error(line,"ما قدرتش نربط وسيطاً في الاستعلام."); }
}
static Value db_run(int line,Value h,Value sql_v,int query,
                    Value* params,int nparams){
    sqlite3* db=db_lookup(line,h);
    char* sql=value_to_string(sql_v);
    const char* tail=sql;
    Value rows=rumh_list(line,0);
    int first=1;
    while(1){
        while(*tail==' '||*tail=='\t'||*tail=='\n'||*tail=='\r'||*tail==';') tail++;
        if(!*tail) break;
        sqlite3_stmt* st=NULL; const char* next=NULL;
        int rc=p_sqlite3_prepare(db,tail,-1,&st,&next);
        if(rc!=0||!st){ free(sql); if(st)p_sqlite3_finalize(st); db_fail(line,db); }
        if(first&&nparams) db_bind(line,st,params,nparams);
        else if(nparams&&!first){ p_sqlite3_finalize(st); free(sql);
            rumh_error(line,"الوسائط المربوطة تخدم مع أمر SQL واحد فقط."); }
        while(1){
            rc=p_sqlite3_step(st);
            if(rc==100){ /* صف */
                if(query){
                    Value card=rumh_card(line,0);
                    int cols=p_sqlite3_column_count(st);
                    for(int c=0;c<cols;c++){
                        const char* name=p_sqlite3_column_name(st,c);
                        int type=p_sqlite3_column_type(st,c);
                        Value val;
                        if(type==1) val=v_int(p_sqlite3_column_int64(st,c));
                        else if(type==2) val=v_double(p_sqlite3_column_double(st,c));
                        else if(type==5) val=v_nil();
                        else { const unsigned char* t=
                                p_sqlite3_column_text(st,c);
                            val=v_str(t?(const char*)t:""); }
                        map_set(card.map,name?name:"",val);
                    }
                    list_push(&rows,card);
                }
                continue;
            }
            break;
        }
        p_sqlite3_finalize(st);
        if(rc!=101){ free(sql); db_fail(line,db); }
        tail=next?next:tail+strlen(tail);
        first=0;
        if(query) break; /* الاستعلام أمر واحد */
    }
    free(sql);
    if(query) return rows;
    return v_int(p_sqlite3_changes(db));
}
static Value rumh_db_exec(int line,Value h,Value sql,int nparams,...){
    Value params[64]; va_list ap; va_start(ap,nparams);
    for(int i=0;i<nparams&&i<64;i++) params[i]=va_arg(ap,Value);
    va_end(ap);
    return db_run(line,h,sql,0,params,nparams<64?nparams:64);
}
static Value rumh_db_query(int line,Value h,Value sql,int nparams,...){
    Value params[64]; va_list ap; va_start(ap,nparams);
    for(int i=0;i<nparams&&i<64;i++) params[i]=va_arg(ap,Value);
    va_end(ap);
    return db_run(line,h,sql,1,params,nparams<64?nparams:64);
}

/* --- الشبكة: libcurl بـdlopen (HTTP+HTTPS+تحويلات)، وإلا مقابس HTTP --- */
typedef struct { char* buf; size_t len,cap; } StrBuf;
static size_t curl_write_cb(void* data,size_t size,size_t nmemb,void* user){
    StrBuf* b=user; size_t n=size*nmemb;
    if(b->len+n+1>b->cap){ while(b->len+n+1>b->cap)b->cap=b->cap?b->cap*2:4096;
        b->buf=realloc(b->buf,b->cap); }
    memcpy(b->buf+b->len,data,n); b->len+=n; b->buf[b->len]=0;
    return n;
}
static void* curl_lib; static int curl_tried;
static void* (*p_curl_easy_init)(void);
static int (*p_curl_easy_setopt)(void*,int,...);
static int (*p_curl_easy_perform)(void*);
static int (*p_curl_easy_getinfo)(void*,int,...);
static void (*p_curl_easy_cleanup)(void*);
static void* (*p_curl_slist_append)(void*,const char*);
static void (*p_curl_slist_free_all)(void*);
static int curl_load(void){
    if(curl_tried) return curl_lib!=NULL;
    curl_tried=1;
    if(getenv("RUMH_NO_CURL")) return 0;
    curl_lib=dlopen("libcurl.so.4",RTLD_NOW);
    if(!curl_lib) curl_lib=dlopen("libcurl.so",RTLD_NOW);
    if(!curl_lib) return 0;
    p_curl_easy_init=dlsym(curl_lib,"curl_easy_init");
    p_curl_easy_setopt=dlsym(curl_lib,"curl_easy_setopt");
    p_curl_easy_perform=dlsym(curl_lib,"curl_easy_perform");
    p_curl_easy_getinfo=dlsym(curl_lib,"curl_easy_getinfo");
    p_curl_easy_cleanup=dlsym(curl_lib,"curl_easy_cleanup");
    p_curl_slist_append=dlsym(curl_lib,"curl_slist_append");
    p_curl_slist_free_all=dlsym(curl_lib,"curl_slist_free_all");
    if(!p_curl_easy_init||!p_curl_easy_setopt||!p_curl_easy_perform
       ||!p_curl_easy_getinfo||!p_curl_easy_cleanup
       ||!p_curl_slist_append||!p_curl_slist_free_all){ curl_lib=NULL; return 0; }
    return 1;
}
#define RUMH_CURLOPT_URL 10002
#define RUMH_CURLOPT_WRITEFUNCTION 20011
#define RUMH_CURLOPT_WRITEDATA 10001
#define RUMH_CURLOPT_FOLLOWLOCATION 52
#define RUMH_CURLOPT_POST 47
#define RUMH_CURLOPT_POSTFIELDS 10015
#define RUMH_CURLOPT_POSTFIELDSIZE 60
#define RUMH_CURLOPT_TIMEOUT 13
#define RUMH_CURLOPT_USERAGENT 10018
#define RUMH_CURLOPT_HTTPHEADER 10023
#define RUMH_CURLOPT_HEADERFUNCTION 20079
#define RUMH_CURLOPT_HEADERDATA 10029
#define RUMH_CURLINFO_RESPONSE_CODE 2097154
/* رؤوس الطلب: قائمة نصوص «الاسم: القيمة» أو بطاقة اسم/قيمة.
   أسطر جديدة داخل رأس ممنوعة (حقن رؤوس). */
static int header_bad(const char* s){
    return strchr(s,'\r')||strchr(s,'\n'); }
static char** http_headers_list(int line,Value headers,int* out_n){
    *out_n=0;
    if(headers.type==0) return NULL;
    char** list=NULL; int n=0,cap=0;
    #define PUSH_HEADER(txt) do{ if(n>=cap){cap=cap?cap*2:8; \
        list=realloc(list,cap*sizeof(char*));} list[n++]=(txt); }while(0)
    if(headers.type==5){
        for(int i=0;i<headers.list->len;i++){
            char* h=value_to_string(headers.list->items[i]);
            if(header_bad(h)||!strchr(h,':')){ free(h);
                rumh_error(line,"كل رأس خاصو يكون بحال «الاسم: القيمة» بلا سطر جديد."); }
            PUSH_HEADER(h);
        }
    } else if(headers.type==6||headers.type==7){
        for(int i=0;i<headers.map->len;i++){
            char* val=value_to_string(headers.map->vals[i]);
            const char* key=headers.map->keys[i];
            if(header_bad(key)||header_bad(val)||strchr(key,':')){ free(val);
                rumh_error(line,"اسم الرأس أو قيمته فيه حرف ممنوع."); }
            char* h=malloc(strlen(key)+strlen(val)+3);
            sprintf(h,"%s: %s",key,val); free(val);
            PUSH_HEADER(h);
        }
    } else {
        rumh_error(line,"الرؤوس خاصها قائمة نصوص أو بطاقة.");
    }
    #undef PUSH_HEADER
    *out_n=n; return list;
}
static void http_headers_free(char** list,int n){
    for(int i=0;i<n;i++) free(list[i]); free(list); }
typedef struct { Value headers; } HeaderSink;
static size_t curl_header_cb(void* data,size_t size,size_t nmemb,void* user){
    HeaderSink* sink=user; size_t n=size*nmemb;
    char* line=malloc(n+1); memcpy(line,data,n); line[n]=0;
    while(n&&(line[n-1]=='\n'||line[n-1]=='\r')) line[--n]=0;
    if(!strncmp(line,"HTTP/",5)){
        /* كتلة جديدة (تحويل): الرؤوس السابقة تُنسى */
        sink->headers=rumh_list(0,0);
    } else if(n&&strchr(line,':')){
        list_push(&sink->headers,v_str(line));
    }
    free(line); return size*nmemb;
}
static Value http_result(int line,long status,char* body,Value headers,
                         int full){
    if(!full&&status>=400){ free(body); char buf[256];
        snprintf(buf,sizeof buf,"الخادم رجّع خطأ %ld.",status);
        rumh_error(line,buf); }
    if(!full) return v_str_own(body?body:xstrdup(""));
    Value card=rumh_card(line,0);
    map_set(card.map,"الحالة",v_int(status));
    map_set(card.map,"النص",v_str_own(body?body:xstrdup("")));
    map_set(card.map,"الرؤوس",headers);
    return card;
}
static Value http_via_curl(int line,const char* url,const char* post_data,
                           char** req_headers,int n_headers,int full){
    void* c=p_curl_easy_init();
    if(!c) rumh_error(line,"ما قدرتش نبدا الاتصال بالشبكة.");
    StrBuf b={0};
    HeaderSink sink; sink.headers=rumh_list(line,0);
    p_curl_easy_setopt(c,RUMH_CURLOPT_URL,url);
    p_curl_easy_setopt(c,RUMH_CURLOPT_WRITEFUNCTION,curl_write_cb);
    p_curl_easy_setopt(c,RUMH_CURLOPT_WRITEDATA,&b);
    p_curl_easy_setopt(c,RUMH_CURLOPT_HEADERFUNCTION,curl_header_cb);
    p_curl_easy_setopt(c,RUMH_CURLOPT_HEADERDATA,&sink);
    p_curl_easy_setopt(c,RUMH_CURLOPT_FOLLOWLOCATION,1L);
    p_curl_easy_setopt(c,RUMH_CURLOPT_TIMEOUT,10L);
    p_curl_easy_setopt(c,RUMH_CURLOPT_USERAGENT,"RUMH/1.4");
    void* slist=NULL;
    for(int i=0;i<n_headers;i++)
        slist=p_curl_slist_append(slist,req_headers[i]);
    if(slist) p_curl_easy_setopt(c,RUMH_CURLOPT_HTTPHEADER,slist);
    if(post_data){
        p_curl_easy_setopt(c,RUMH_CURLOPT_POST,1L);
        p_curl_easy_setopt(c,RUMH_CURLOPT_POSTFIELDS,post_data);
        p_curl_easy_setopt(c,RUMH_CURLOPT_POSTFIELDSIZE,(long)strlen(post_data));
    }
    int rc=p_curl_easy_perform(c);
    long status=0;
    p_curl_easy_getinfo(c,RUMH_CURLINFO_RESPONSE_CODE,&status);
    if(slist) p_curl_slist_free_all(slist);
    p_curl_easy_cleanup(c);
    if(rc!=0){ free(b.buf);
        rumh_error(line,"ما قدرتش نتصل بالرابط. تأكد من الرابط والاتصال."); }
    return http_result(line,status,b.buf,sink.headers,full);
}
static char* dechunk(const char* body){
    size_t cap=strlen(body)+1,len=0; char* out=malloc(cap);
    const char* p=body;
    while(1){ char* end; long n=strtol(p,&end,16);
        if(end==p||n<0) break;
        p=end; while(*p=='\r'||*p=='\n')p++;
        if(n==0) break;
        memcpy(out+len,p,n); len+=n; p+=n;
        while(*p=='\r'||*p=='\n')p++; }
    out[len]=0; return out;
}
static Value http_via_socket(int line,const char* url,const char* post_data,
                             char** req_headers,int n_headers,int full,
                             int depth){
    if(!strncmp(url,"https://",8))
        rumh_error(line,"HTTPS خاصو مكتبة libcurl وما لقيناهاش في هاد الجهاز. HTTP خدام.");
    if(strncmp(url,"http://",7))
        rumh_error(line,"الرابط خاصو يبدا بـhttp:// أو https://.");
    const char* rest=url+7;
    const char* slash=strchr(rest,'/');
    char hostport[512]; const char* path=slash?slash:"/";
    size_t hn=slash?(size_t)(slash-rest):strlen(rest);
    if(hn>=sizeof hostport) rumh_error(line,"الرابط طويل بزاف.");
    memcpy(hostport,rest,hn); hostport[hn]=0;
    char host[512]; char portbuf[16]="80"; const char* port=portbuf;
    snprintf(host,sizeof host,"%s",hostport);
    char* colon=strrchr(host,':');
    if(colon){ *colon=0; snprintf(portbuf,sizeof portbuf,"%s",colon+1); }
    struct addrinfo hints={0},*res=NULL;
    hints.ai_family=AF_UNSPEC; hints.ai_socktype=SOCK_STREAM;
    if(getaddrinfo(host,port,&hints,&res)!=0||!res)
        rumh_error(line,"ما قدرتش نلقى الخادم. تأكد من الرابط.");
    int sock=-1;
    for(struct addrinfo* ai=res;ai;ai=ai->ai_next){
        sock=socket(ai->ai_family,ai->ai_socktype,ai->ai_protocol);
        if(sock<0) continue;
        struct timeval tv={10,0};
        setsockopt(sock,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv);
        setsockopt(sock,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof tv);
        if(connect(sock,ai->ai_addr,ai->ai_addrlen)==0) break;
        close(sock); sock=-1;
    }
    freeaddrinfo(res);
    if(sock<0) rumh_error(line,"ما قدرتش نتصل بالخادم.");
    StrBuf req={0};
    char head[4096];
    if(post_data)
        snprintf(head,sizeof head,
            "POST %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: RUMH/1.4\r\n"
            "Content-Type: text/plain; charset=utf-8\r\n"
            "Content-Length: %zu\r\n",path,hostport,strlen(post_data));
    else
        snprintf(head,sizeof head,
            "GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: RUMH/1.4\r\n",
            path,hostport);
    curl_write_cb(head,1,strlen(head),&req);
    for(int i=0;i<n_headers;i++){
        curl_write_cb(req_headers[i],1,strlen(req_headers[i]),&req);
        curl_write_cb("\r\n",1,2,&req);
    }
    curl_write_cb("Connection: close\r\n\r\n",1,21,&req);
    if(post_data) curl_write_cb((void*)post_data,1,strlen(post_data),&req);
    size_t sent=0;
    while(sent<req.len){
        ssize_t w=send(sock,req.buf+sent,req.len-sent,0);
        if(w<=0){ close(sock); free(req.buf);
            rumh_error(line,"ما قدرتش نصيفط الطلب."); }
        sent+=(size_t)w;
    }
    free(req.buf);
    StrBuf b={0}; char chunk[4096]; ssize_t n;
    while((n=recv(sock,chunk,sizeof chunk,0))>0){
        if(b.len+n+1>b.cap){ while(b.len+n+1>b.cap)b.cap=b.cap?b.cap*2:8192;
            b.buf=realloc(b.buf,b.cap); }
        memcpy(b.buf+b.len,chunk,n); b.len+=n; b.buf[b.len]=0;
    }
    close(sock);
    if(!b.buf) rumh_error(line,"الخادم ما جاوبش.");
    int status=0; sscanf(b.buf,"HTTP/%*s %d",&status);
    char* split=strstr(b.buf,"\r\n\r\n");
    char* headers_end=split?split:b.buf;
    char* body=split?split+4:b.buf;
    Value resp_headers=rumh_list(line,0);
    for(char* p=b.buf;p<headers_end;){
        char* e=strstr(p,"\r\n"); if(!e||e>headers_end)e=headers_end;
        if(p!=b.buf&&e>p){
            char* h=malloc(e-p+1); memcpy(h,p,e-p); h[e-p]=0;
            if(strchr(h,':')) list_push(&resp_headers,v_str(h));
            free(h);
        }
        if(e>=headers_end) break;
        p=e+2;
    }
    if((status==301||status==302||status==303||status==307||status==308)
       && depth<5){
        char* loc=NULL;
        for(char* p=b.buf;p<headers_end;p++){
            if((p==b.buf||p[-1]=='\n')&&!strncasecmp(p,"Location:",9)){
                p+=9; while(*p==' ')p++;
                char* e=strstr(p,"\r\n"); if(!e)e=p+strlen(p);
                loc=malloc(e-p+1); memcpy(loc,p,e-p); loc[e-p]=0; break; }
        }
        if(loc){
            char next[2048];
            if(!strncmp(loc,"http",4)) snprintf(next,sizeof next,"%s",loc);
            else if(loc[0]=='/')
                snprintf(next,sizeof next,"http://%s%s",hostport,loc);
            else snprintf(next,sizeof next,"http://%s/%s",hostport,loc);
            free(loc); free(b.buf);
            return http_via_socket(line,next,
                status==303?NULL:post_data,req_headers,n_headers,full,
                depth+1);
        }
    }
    int chunked=0;
    for(char* p=b.buf;p<headers_end;p++)
        if(!strncasecmp(p,"Transfer-Encoding:",18)&&strcasestr(p,"chunked")
           &&strcasestr(p,"chunked")<headers_end) chunked=1;
    char* plain=chunked?dechunk(body):xstrdup(body);
    free(b.buf);
    return http_result(line,status,plain,resp_headers,full);
}
static Value http_request(int line,Value url_v,const char* post_data,
                          Value headers,int full){
    char* url=value_to_string(url_v);
    int n_headers=0;
    char** req_headers=http_headers_list(line,headers,&n_headers);
    Value r = curl_load()
        ? http_via_curl(line,url,post_data,req_headers,n_headers,full)
        : http_via_socket(line,url,post_data,req_headers,n_headers,full,0);
    http_headers_free(req_headers,n_headers);
    free(url); return r;
}
static Value rumh_fetch(int line,Value url_v){
    return http_request(line,url_v,NULL,v_nil(),0);
}
static Value rumh_fetch_headers(int line,Value url_v,Value headers){
    return http_request(line,url_v,NULL,headers,0);
}
static Value rumh_fetch_full(int line,Value url_v,Value headers){
    return http_request(line,url_v,NULL,headers,1);
}
static Value rumh_send_headers(int line,Value url_v,Value data_v,
                               Value headers){
    char* data=value_to_string(data_v);
    Value r=http_request(line,url_v,data,headers,0);
    free(data); return r;
}
static Value rumh_send_full(int line,Value url_v,Value data_v,Value headers){
    char* data=value_to_string(data_v);
    Value r=http_request(line,url_v,data,headers,1);
    free(data); return r;
}
static void rumh_send(int line,Value v,Value url_v){
    char* data=value_to_string(v);
    Value r=http_request(line,url_v,data,v_nil(),0);
    free(r.s); free(data);
}

/* ===== خادم HTTP أصلي — عملية فرعية لكل اتصال ===== */

static int hex_val(char c){
    if(c>='0'&&c<='9')return c-'0';
    if(c>='a'&&c<='f')return c-'a'+10;
    if(c>='A'&&c<='F')return c-'A'+10;
    return -1;
}
static char* url_decode(const char* s,int plus_space){
    char* r=malloc(strlen(s)+1); size_t o=0;
    for(size_t i=0;s[i];i++){
        if(s[i]=='%'&&hex_val(s[i+1])>=0&&hex_val(s[i+2])>=0){
            r[o++]=(char)(hex_val(s[i+1])*16+hex_val(s[i+2])); i+=2;
        } else if(s[i]=='+'&&plus_space) r[o++]=' ';
        else r[o++]=s[i];
    }
    r[o]=0; return r;
}
/* مطابقة مسار بمعاملات «/مستخدم/:الاسم»؛ عند النجاح تُعرّف المعاملات في البيئة */
static int route_match(const char* pattern,const char* path,Env* env){
    char* pat=xstrdup(pattern); char* pth=xstrdup(path);
    char* psave=NULL; char* qsave=NULL;
    char* pseg=strtok_r(pat,"/",&psave);
    char* qseg=strtok_r(pth,"/",&qsave);
    char* names[32]; char* vals[32]; int np=0, ok=1;
    while(pseg&&qseg){
        if(pseg[0]==':'&&pseg[1]){
            if(np<32){ names[np]=xstrdup(pseg+1); vals[np]=url_decode(qseg,0); np++; }
        } else {
            char* dec=url_decode(qseg,0);
            if(strcmp(pseg,dec)) ok=0;
            free(dec);
            if(!ok) break;
        }
        pseg=strtok_r(NULL,"/",&psave);
        qseg=strtok_r(NULL,"/",&qsave);
    }
    if(pseg||qseg) ok=0;
    if(!strcmp(pattern,"/")&&!strcmp(path,"/")) ok=1;
    if(ok) for(int i=0;i<np;i++) env_define(env,names[i],v_str(vals[i]));
    for(int i=0;i<np;i++){ free(names[i]); free(vals[i]); }
    free(pat); free(pth);
    return ok;
}
static long header_content_length(const char* req){
    const char* p=req;
    while((p=strcasestr(p,"Content-Length:"))!=NULL){
        if(p==req||p[-1]=='\n') return strtol(p+15,NULL,10);
        p+=15;
    }
    return 0;
}
typedef Value (*RumhRouteFn)(Env*,Value*,int,int);
static void rumh_handle_client(int cli,Env* env,const char** paths,RumhRouteFn* fns,int nroutes,RumhRouteFn fallback,int line){
    struct timeval tv={5,0};
    setsockopt(cli,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv);
    static char req[262144]; size_t used=0;
    char* hdr_end=NULL; long want_body=0;
    while(used<sizeof(req)-1){
        ssize_t r=recv(cli,req+used,sizeof(req)-1-used,0);
        if(r<=0)break;
        used+=(size_t)r; req[used]=0;
        if(!hdr_end){
            hdr_end=strstr(req,"\r\n\r\n");
            if(hdr_end) want_body=header_content_length(req);
        }
        if(hdr_end&&(long)(used-(size_t)(hdr_end+4-req))>=want_body)break;
    }
    req[used]=0;
    char method[16]={0}, rawpath[2048]={0};
    sscanf(req,"%15s %2047s",method,rawpath);
    char* query_str=NULL;
    char* qmark=strchr(rawpath,'?');
    if(qmark){ *qmark=0; query_str=qmark+1; }
    char* path=url_decode(rawpath,0);
    if(!path[0]){ free(path); path=xstrdup("/"); }
    const char* req_body=hdr_end?hdr_end+4:"";
    env_define(env,"المسار",v_str(path));
    env_define(env,"الطريقة",v_str(method));
    env_define(env,"الجسم",v_str(req_body));
    { Value card={0}; card.type=6; card.map=calloc(1,sizeof(Map));
      if(query_str&&*query_str){
          char* qs=xstrdup(query_str); char* save=NULL;
          for(char* pair=strtok_r(qs,"&",&save);pair;pair=strtok_r(NULL,"&",&save)){
              char* eq=strchr(pair,'=');
              char* k; char* v;
              if(eq){ *eq=0; k=url_decode(pair,1); v=url_decode(eq+1,1); }
              else { k=url_decode(pair,1); v=xstrdup(""); }
              map_set(card.map,k,v_str(v)); free(k); free(v);
          }
          free(qs);
      }
      env_define(env,"الاستعلام",card); }
    RumhRouteFn fn=NULL; int status=404;
    for(int i=0;i<nroutes;i++)
        if(route_match(paths[i],path,env)){ fn=fns[i]; status=200; break; }
    free(path);
    if(!fn)fn=fallback;
    char* body=NULL;
    if(fn){
        jmp_buf jb;
        if(setjmp(jb)==0){
            try_push(&jb);
            Value out=fn(env,NULL,0,line);
            try_pop();
            body=value_to_string(out);
        } else {
            status=500; body=xstrdup("وقع خطأ في الخادم.");
        }
    } else body=xstrdup("ما تلقاش");
    const char* ctype="text/plain; charset=utf-8";
    const char* p=body; while(*p==' '||*p=='\n'||*p=='\r'||*p=='\t')p++;
    if(!strncmp(p,"<!DOCTYPE",9)||!strncmp(p,"<html",5))
        ctype="text/html; charset=utf-8";
    else if(*p=='{'||*p=='[')
        ctype="application/json; charset=utf-8";
    char head[512];
    int hn=snprintf(head,sizeof head,
        "HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\nConnection: close\r\n\r\n",
        status,status==200?"OK":status==404?"Not Found":"Error",
        ctype,strlen(body));
    send(cli,head,hn,0);
    send(cli,body,strlen(body),0);
    free(body);
}
static void rumh_serve(int line,Env* env,Value port_v,int nroutes,...){
    /* وسائط متغيرة: مسار، دالة، مسار، دالة... ثم دالة الاحتياط أو NULL */
    const char* paths[128]; RumhRouteFn fns[128];
    va_list ap; va_start(ap,nroutes);
    for(int i=0;i<nroutes&&i<128;i++){
        paths[i]=va_arg(ap,const char*);
        fns[i]=va_arg(ap,RumhRouteFn);
    }
    RumhRouteFn fallback=va_arg(ap,RumhRouteFn);
    va_end(ap);
    int port=(int)as_double(port_v);
    signal(SIGPIPE,SIG_IGN);
    int srv=socket(AF_INET,SOCK_STREAM,0);
    if(srv<0)rumh_error(line,"ما قدرش الخادم يفتح مقبساً.");
    int one=1; setsockopt(srv,SOL_SOCKET,SO_REUSEADDR,&one,sizeof one);
    struct sockaddr_in addr={0};
    addr.sin_family=AF_INET; addr.sin_addr.s_addr=INADDR_ANY;
    addr.sin_port=htons((unsigned short)port);
    if(bind(srv,(struct sockaddr*)&addr,sizeof addr)<0||listen(srv,128)<0){
        char buf[256];
        snprintf(buf,sizeof buf,"ما قدرش الخادم يفتح المنفذ %d. ربما المنفذ مستعمل.",port);
        rumh_error(line,buf);
    }
    printf("الخادم خدام على المنفذ %d\n",port); fflush(stdout);
    signal(SIGCHLD,SIG_IGN); /* لا عمليات زومبي */
    for(;;){
        int cli=accept(srv,NULL,NULL);
        if(cli<0)continue;
        pid_t pid=fork();
        if(pid==0){
            /* عملية فرعية لكل طلب: تزامن حقيقي، وذاكرة الطلب كلها
               تتحرر بخروج العملية (ساحة ذاكرة لكل طلب) */
            close(srv);
            rumh_handle_client(cli,env,paths,fns,nroutes,fallback,line);
            close(cli);
            fflush(NULL);
            _exit(0);
        }
        if(pid>0){ close(cli); continue; }
        /* فشل fork: خدم الطلب هنا مباشرة */
        rumh_handle_client(cli,env,paths,fns,nroutes,fallback,line);
        close(cli);
    }
}

/* ===== نظام: سرد مجلد وتشغيل أمر — أصلي بلا Python ===== */
static int cmp_strp(const void* a,const void* b){
    return strcmp(*(char* const*)a,*(char* const*)b);
}
static Value rumh_list_dir(int line,Value path_v){
    char* path=value_to_string(path_v);
    DIR* dir=opendir(path[0]?path:".");
    if(!dir){ char buf[512];
        snprintf(buf,sizeof buf,"ما قدرتش نفتح المجلد «%s». تأكد من المسار.",path);
        free(path); rumh_error(line,buf); }
    char** names=NULL; int len=0,cap=0;
    struct dirent* ent;
    while((ent=readdir(dir))!=NULL){
        if(!strcmp(ent->d_name,".")||!strcmp(ent->d_name,"..")) continue;
        if(len>=cap){ cap=cap?cap*2:16; names=realloc(names,cap*sizeof(char*)); }
        names[len++]=xstrdup(ent->d_name);
    }
    closedir(dir); free(path);
    qsort(names,len,sizeof(char*),cmp_strp);
    Value r={0}; r.type=5; r.list=calloc(1,sizeof(List));
    for(int i=0;i<len;i++){ list_push(&r,v_str_own(names[i])); }
    free(names);
    return r;
}
/* يشغّل أمراً في صدفة النظام ويلتقط مخرجاته (القياسية والخطأ معاً)
   ورمز خروجه، في بطاقة فيها «النص» و«الرمز». لا يرمي خطأ عند فشل
   الأمر نفسه؛ الرمز يقول النتيجة. */
static Value rumh_run_command(int line,Value cmd_v){
    char* cmd=value_to_string(cmd_v);
    int fds[2];
    if(pipe(fds)!=0){ free(cmd); rumh_error(line,"ما قدرتش نبدا الأمر."); }
    pid_t pid=fork();
    if(pid<0){ close(fds[0]); close(fds[1]); free(cmd);
        rumh_error(line,"ما قدرتش نبدا الأمر."); }
    if(pid==0){
        dup2(fds[1],1); dup2(fds[1],2);
        close(fds[0]); close(fds[1]);
        execl("/bin/sh","sh","-c",cmd,(char*)NULL);
        _exit(127);
    }
    close(fds[1]); free(cmd);
    size_t cap=4096,len=0; char* buf=malloc(cap); ssize_t n;
    while((n=read(fds[0],buf+len,cap-len-1))>0){ len+=(size_t)n;
        if(cap-len<1024){ cap*=2; buf=realloc(buf,cap); } }
    close(fds[0]); buf[len]=0;
    int status=0;
    while(waitpid(pid,&status,0)<0&&errno==EINTR) {}
    int code=WIFEXITED(status)?WEXITSTATUS(status)
             :WIFSIGNALED(status)?128+WTERMSIG(status):1;
    Value r={0}; r.type=6; r.map=calloc(1,sizeof(Map));
    map_set(r.map,"النص",v_str_own(buf));
    map_set(r.map,"الرمز",v_int(code));
    return r;
}

static void rumh_init_args(int argc,char** argv){
    /* مكدس كبير للتكرار العميق (منفّذ يشغّل منفّذاً) */
    struct rlimit rl;
    if(getrlimit(RLIMIT_STACK,&rl)==0&&rl.rlim_cur<512*1024*1024){
        rl.rlim_cur=512*1024*1024;
        if(rl.rlim_max!=RLIM_INFINITY&&rl.rlim_cur>rl.rlim_max) rl.rlim_cur=rl.rlim_max;
        setrlimit(RLIMIT_STACK,&rl);
    }
    global_env=env_new(NULL);
    srand((unsigned)(time(NULL)^getpid()));
    Value args={0}; args.type=5; args.list=calloc(1,sizeof(List));
    for(int i=1;i<argc;i++) list_push(&args,v_str(argv[i]));
    env_define(global_env,"وسائط_البرنامج",args);
    env_define(global_env,"آخر_قيمة",v_nil());
    env_define(global_env,"آخر_اسم",v_nil());
}
static void rumh_init(void){ rumh_init_args(0,NULL); }
#endif
