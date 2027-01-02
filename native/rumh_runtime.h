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
#include <errno.h>
#include <sys/types.h>
#include <signal.h>
#include <pthread.h>
#include <dirent.h>
#include <stdint.h>
#include <locale.h>
#include <fcntl.h>
#include <sys/stat.h>
#ifdef _WIN32
/* ===== طبقة توافق Windows (MinGW-w64 / zig cc -target windows-gnu) =====
   الهدف: نفس كود runtime يعمل على Windows بلا نسخة ثانية.
   المقابس Winsock، والفتح الديناميكي LoadLibrary، والمسارات
   العربية UTF-8 عبر دوال Wide، والتعبيرات النمطية بمحرك صغير
   مدمج (لا regex.h في MinGW). حدود صادقة موثقة في docs/ويندوز.md. */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <io.h>
#include <shellapi.h>
#define RTLD_NOW 0
#define RTLD_GLOBAL 0
static char rumh_dl_err[256];
static const char* rumh_dlerror(void){ return rumh_dl_err[0]?rumh_dl_err:NULL; }
#define dlerror rumh_dlerror
static void* rumh_dlopen(const char* path,int flags){
    (void)flags;
    /* أسماء مكتبات لينكس في الكود تُترجم لأسماء DLL المعروفة */
    static const struct{const char* so;const char* dll[4];} map[]={
        {"libgc.so.1",{"libgc.dll","gc.dll",NULL,NULL}},
        {"libssl.so.3",{"libssl-3-x64.dll","libssl-3.dll","libssl.dll",NULL}},
        {"libssl.so",{"libssl-3-x64.dll","libssl-3.dll","libssl.dll",NULL}},
        {"libsqlite3.so.0",{"sqlite3.dll","libsqlite3-0.dll",NULL,NULL}},
        {"libsqlite3.so",{"sqlite3.dll","libsqlite3-0.dll",NULL,NULL}},
        {"libcurl.so.4",{"libcurl.dll","libcurl-x64.dll",NULL,NULL}},
        {"libcurl.so",{"libcurl.dll","libcurl-x64.dll",NULL,NULL}},
        {"libSDL2-2.0.so.0",{"SDL2.dll",NULL,NULL,NULL}},
        {"libfreetype.so.6",{"libfreetype.dll","freetype.dll",NULL,NULL}},
        {"libz.so.1",{"zlib1.dll","libz.dll",NULL,NULL}},
        {"libz.so",{"zlib1.dll","libz.dll",NULL,NULL}},
        {"libjpeg.so.8",{"libjpeg-8.dll","jpeg62.dll",NULL,NULL}},
        {"libpng16.so.16",{"libpng16-16.dll","libpng16.dll",NULL,NULL}},
    };
    rumh_dl_err[0]=0;
    for(size_t i=0;i<sizeof map/sizeof map[0];i++)
        if(!strcmp(path,map[i].so)){
            for(int j=0;j<4&&map[i].dll[j];j++){
                HMODULE h=LoadLibraryA(map[i].dll[j]);
                if(h) return (void*)h;
            }
            snprintf(rumh_dl_err,sizeof rumh_dl_err,
                     "%s: DLL غير موجودة بجانب البرنامج أو في PATH",path);
            return NULL;
        }
    HMODULE h=LoadLibraryA(path);
    if(!h) snprintf(rumh_dl_err,sizeof rumh_dl_err,
                    "%s: تعذّر تحميل المكتبة (رمز Windows %lu)",
                    path,(unsigned long)GetLastError());
    return (void*)h;
}
#define dlopen(p,f) rumh_dlopen(p,f)
static void* rumh_dlsym(void* h,const char* name){
    void* p=(void*)GetProcAddress((HMODULE)h,name);
    if(!p) snprintf(rumh_dl_err,sizeof rumh_dl_err,
                    "%s: الدالة غير موجودة في المكتبة",name);
    return p;
}
#define dlsym(h,n) rumh_dlsym(h,n)
static int rumh_dlclose(void* h){ return FreeLibrary((HMODULE)h)?0:-1; }
#define dlclose(h) rumh_dlclose(h)
/* مسارات UTF-8: fopen العادية على Windows تفسر البايتات بترميز
   النظام فتنكسر الأسماء العربية؛ نحوّل إلى Wide. */
static wchar_t* rumh_utf8_to_wide(const char* s){
    int n=MultiByteToWideChar(CP_UTF8,0,s,-1,NULL,0);
    if(n<=0) return NULL;
    wchar_t* w=(wchar_t*)malloc((size_t)n*sizeof(wchar_t));
    if(w) MultiByteToWideChar(CP_UTF8,0,s,-1,w,n);
    return w;
}
static FILE* rumh_fopen_win(const char* path,const char* mode){
    wchar_t* wp=rumh_utf8_to_wide(path);
    wchar_t* wm=rumh_utf8_to_wide(mode);
    FILE* f=(wp&&wm)?_wfopen(wp,wm):NULL;
    free(wp); free(wm);
    return f;
}
#define fopen(p,m) rumh_fopen_win(p,m)
static int rumh_remove_win(const char* path){
    wchar_t* wp=rumh_utf8_to_wide(path);
    int rc=wp?_wremove(wp):-1; free(wp); return rc;
}
#define remove(p) rumh_remove_win(p)
static int rumh_rename_win(const char* a,const char* b){
    wchar_t* wa=rumh_utf8_to_wide(a);
    wchar_t* wb=rumh_utf8_to_wide(b);
    int rc=(wa&&wb)?_wrename(wa,wb):-1;
    free(wa); free(wb); return rc;
}
#define rename(a,b) rumh_rename_win(a,b)
static int rumh_access_win(const char* path,int mode){
    wchar_t* wp=rumh_utf8_to_wide(path);
    int rc=wp?_waccess(wp,mode):-1; free(wp); return rc;
}
#define access(p,m) rumh_access_win(p,m)
static int rumh_stat_win(const char* path,struct stat* st){
    wchar_t* wp=rumh_utf8_to_wide(path);
    if(!wp) return -1;
    DWORD attr=GetFileAttributesW(wp); free(wp);
    if(attr==INVALID_FILE_ATTRIBUTES) return -1;
    memset(st,0,sizeof *st);
    st->st_mode=(attr&FILE_ATTRIBUTE_DIRECTORY)?S_IFDIR:S_IFREG;
    return 0;
}
#define stat(p,st) rumh_stat_win(p,st)
/* getline وstrcasestr غير موجودتين في MinGW */
static ssize_t rumh_getline_win(char** lineptr,size_t* n,FILE* f){
    if(!*lineptr||*n==0){ *n=128; *lineptr=(char*)malloc(*n); }
    size_t len=0; int c;
    while((c=fgetc(f))!=EOF){
        if(len+2>*n){ *n*=2; *lineptr=(char*)realloc(*lineptr,*n); }
        (*lineptr)[len++]=(char)c;
        if(c=='\n') break;
    }
    if(len==0) return -1;
    (*lineptr)[len]=0;
    return (ssize_t)len;
}
#define getline(l,n,f) rumh_getline_win(l,n,f)
static char* rumh_strcasestr_win(const char* hay,const char* needle){
    size_t nl=strlen(needle);
    if(!nl) return (char*)hay;
    for(const char* p=hay;*p;p++)
        if(!strncasecmp(p,needle,nl)) return (char*)p;
    return NULL;
}
#define strcasestr(h,n) rumh_strcasestr_win(h,n)
/* مقابس Winsock: تهيئة مرة، وإغلاق بـclosesocket، ومهلة بالملي ثانية */
static void rumh_winsock_init(void){
    static int done; if(done) return; done=1;
    WSADATA wsa; WSAStartup(MAKEWORD(2,2),&wsa);
}
static int rumh_sock_close_fd(int fd){
    if(fd>=0) return closesocket((SOCKET)fd);
    return -1;
}
static void rumh_set_sock_timeout(int fd,int sec){
#ifdef _WIN32
    DWORD ms=(DWORD)sec*1000;
    setsockopt((SOCKET)fd,SOL_SOCKET,SO_RCVTIMEO,(const char*)&ms,sizeof ms);
    setsockopt((SOCKET)fd,SOL_SOCKET,SO_SNDTIMEO,(const char*)&ms,sizeof ms);
#else
    struct timeval tv; tv.tv_sec=sec; tv.tv_usec=0;
    setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv);
    setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof tv);
#endif
}
/* محرك تعبيرات نمطية صغير لWindows (لا regex.h في MinGW):
   ERE: حرفي، نقطة، أصناف [..] مع [:alpha:] إلخ، ^ $، بدائل |،
   مجموعات التقاط ()، تكرار * + ? {m,n}. مطابقة بأحرف يونيكود
   كاملة لا بايتات، وأطول مطابقة من أيسر موضع كما POSIX.
   حدود: لا مراجع خلفية \1 داخل النمط، وحد خطوات ضد الأنماط
   الكارثية. مختبر بوحدة اختبار على لينكس بفرض المحرك. */
#define REG_EXTENDED 1
#define REG_NOTBOL 2
#define REG_STARTEND 4
typedef struct { long rm_so, rm_eo; } regmatch_t;
typedef struct RumhReNode RumhReNode;
struct RumhReNode {
    int kind; /*0 حرف 1 نقطة 2 صنف 3 بداية 4 نهاية 5 مجموعة 6 بدائل 7 تسلسل 8 تكرار*/
    long cp; int neg; long ranges[32][2]; int nranges; unsigned posix_mask;
    int group; RumhReNode** kids; int nkids; int min, max;
};
typedef struct { RumhReNode* root; size_t re_nsub;
                 RumhReNode** all; int nall, capall; } regex_t;
static long rumh_re_decode(const char* s,long* adv){
    unsigned char c=(unsigned char)*s;
    if(c<0x80){ *adv=1; return c; }
    if((c&0xE0)==0xC0&&(s[1]&0xC0)==0x80){ *adv=2;
        return ((c&0x1F)<<6)|(s[1]&0x3F); }
    if((c&0xF0)==0xE0&&(s[1]&0xC0)==0x80&&(s[2]&0xC0)==0x80){ *adv=3;
        return ((c&0x0F)<<12)|((s[1]&0x3F)<<6)|(s[2]&0x3F); }
    if((c&0xF8)==0xF0&&(s[1]&0xC0)==0x80&&(s[2]&0xC0)==0x80&&(s[3]&0xC0)==0x80){
        *adv=4; return ((c&0x07)<<18)|((s[1]&0x3F)<<12)|((s[2]&0x3F)<<6)|(s[3]&0x3F); }
    *adv=1; return c;
}
typedef struct { const char* p; regex_t* re; int err; } RumhReParser;
static RumhReNode* rumh_re_node(RumhReParser* ps,int kind){
    RumhReNode* n=(RumhReNode*)calloc(1,sizeof(RumhReNode));
    n->kind=kind; n->max=-1;
    if(ps->re->nall>=ps->re->capall){
        ps->re->capall=ps->re->capall?ps->re->capall*2:32;
        ps->re->all=(RumhReNode**)realloc(ps->re->all,
            (size_t)ps->re->capall*sizeof(RumhReNode*));
    }
    ps->re->all[ps->re->nall++]=n;
    return n;
}
static void rumh_re_add(RumhReNode* parent,RumhReNode* kid){
    parent->kids=(RumhReNode**)realloc(parent->kids,
        (size_t)(parent->nkids+1)*sizeof(RumhReNode*));
    parent->kids[parent->nkids++]=kid;
}
static RumhReNode* rumh_re_parse_alt(RumhReParser* ps);
static int rumh_re_posix_bit(const char* name,size_t len){
    static const char* names[]={"alpha","digit","alnum","space","upper",
        "lower","punct","cntrl","print","graph","xdigit","blank"};
    for(int i=0;i<12;i++)
        if(strlen(names[i])==len&&!strncmp(name,names[i],len)) return i;
    return -1;
}
static RumhReNode* rumh_re_parse_class(RumhReParser* ps){
    /* ps->p عند '[' */
    RumhReNode* n=rumh_re_node(ps,2);
    ps->p++;
    if(*ps->p=='^'){ n->neg=1; ps->p++; }
    int first=1;
    while(*ps->p&&(*ps->p!=']'||first)){
        first=0;
        if(ps->p[0]=='['&&ps->p[1]==':'){
            const char* end=strstr(ps->p+2,":]");
            if(end){
                int bit=rumh_re_posix_bit(ps->p+2,(size_t)(end-(ps->p+2)));
                if(bit>=0){ n->posix_mask|=(1u<<bit); ps->p=end+2; continue; }
            }
        }
        long adv; long lo;
        if(*ps->p=='\\'&&ps->p[1]){ ps->p++; lo=rumh_re_decode(ps->p,&adv); ps->p+=adv; }
        else { lo=rumh_re_decode(ps->p,&adv); ps->p+=adv; }
        if(*ps->p=='-'&&ps->p[1]&&ps->p[1]!=']'){
            ps->p++;
            long hi;
            if(*ps->p=='\\'&&ps->p[1]){ ps->p++; hi=rumh_re_decode(ps->p,&adv); ps->p+=adv; }
            else { hi=rumh_re_decode(ps->p,&adv); ps->p+=adv; }
            if(n->nranges<32){ n->ranges[n->nranges][0]=lo;
                               n->ranges[n->nranges][1]=hi; n->nranges++; }
        } else if(n->nranges<32){
            n->ranges[n->nranges][0]=lo; n->ranges[n->nranges][1]=lo;
            n->nranges++;
        }
    }
    if(*ps->p!=']'){ ps->err=1; return n; }
    ps->p++;
    return n;
}
static RumhReNode* rumh_re_parse_atom(RumhReParser* ps){
    const char* p=ps->p;
    if(*p=='('){
        ps->p++;
        RumhReNode* g=rumh_re_node(ps,5);
        g->group=(int)++ps->re->re_nsub;
        RumhReNode* inner=rumh_re_parse_alt(ps);
        rumh_re_add(g,inner);
        if(*ps->p!=')'){ ps->err=1; return g; }
        ps->p++;
        return g;
    }
    if(*p=='[') return rumh_re_parse_class(ps);
    if(*p=='.'){ ps->p++; return rumh_re_node(ps,1); }
    if(*p=='^'){ ps->p++; return rumh_re_node(ps,3); }
    if(*p=='$'){ ps->p++; return rumh_re_node(ps,4); }
    RumhReNode* n=rumh_re_node(ps,0);
    if(*p=='\\'&&p[1]){
        ps->p++;
        if(*ps->p=='n'){ n->cp='\n'; ps->p++; return n; }
        if(*ps->p=='t'){ n->cp='\t'; ps->p++; return n; }
        if(*ps->p=='r'){ n->cp='\r'; ps->p++; return n; }
    }
    long adv; n->cp=rumh_re_decode(ps->p,&adv); ps->p+=adv;
    return n;
}
static RumhReNode* rumh_re_parse_piece(RumhReParser* ps){
    RumhReNode* atom=rumh_re_parse_atom(ps);
    for(;;){
        char c=*ps->p; int mn,mx;
        if(c=='*'){ mn=0; mx=-1; }
        else if(c=='+'){ mn=1; mx=-1; }
        else if(c=='?'){ mn=0; mx=1; }
        else if(c=='{'){
            const char* q=ps->p+1; char* e1; long a=strtol(q,&e1,10);
            if(e1==q) break;
            if(*e1=='}'){ mn=mx=(int)a; ps->p=e1+1; }
            else if(*e1==','){
                if(e1[1]=='}'){ mn=(int)a; mx=-1; ps->p=e1+2; }
                else { char* e2; long b=strtol(e1+1,&e2,10);
                       if(e2==e1+1||*e2!='}') break;
                       mn=(int)a; mx=(int)b; ps->p=e2+1; }
            } else break;
            RumhReNode* r=rumh_re_node(ps,8);
            r->min=mn; r->max=mx; rumh_re_add(r,atom); atom=r;
            continue;
        }
        else break;
        ps->p++;
        RumhReNode* r=rumh_re_node(ps,8);
        r->min=mn; r->max=mx; rumh_re_add(r,atom); atom=r;
    }
    return atom;
}
static RumhReNode* rumh_re_parse_seq(RumhReParser* ps){
    RumhReNode* seq=rumh_re_node(ps,7);
    while(*ps->p&&*ps->p!=')'&&*ps->p!='|')
        rumh_re_add(seq,rumh_re_parse_piece(ps));
    return seq;
}
static RumhReNode* rumh_re_parse_alt(RumhReParser* ps){
    RumhReNode* first=rumh_re_parse_seq(ps);
    if(*ps->p!='|') return first;
    RumhReNode* alt=rumh_re_node(ps,6);
    rumh_re_add(alt,first);
    while(*ps->p=='|'){ ps->p++; rumh_re_add(alt,rumh_re_parse_seq(ps)); }
    return alt;
}
static int rumh_regcomp(regex_t* re,const char* pat,int flags){
    (void)flags;
    memset(re,0,sizeof *re);
    RumhReParser ps={pat,re,0};
    re->root=rumh_re_parse_alt(&ps);
    if(ps.err||*ps.p) return 1;
    return 0;
}
#define regcomp(r,p,f) rumh_regcomp(r,p,f)
static void rumh_regfree(regex_t* re){
    for(int i=0;i<re->nall;i++){ free(re->all[i]->kids); free(re->all[i]); }
    free(re->all); memset(re,0,sizeof *re);
}
#define regfree(r) rumh_regfree(r)
static size_t rumh_regerror(int err,const regex_t* re,char* buf,size_t n){
    (void)err; (void)re;
    const char* m="نمط غير صحيح";
    if(buf&&n) snprintf(buf,n,"%s",m);
    return strlen(m)+1;
}
#define regerror(e,r,b,n) rumh_regerror(e,r,b,n)
typedef struct { long cp; long off; } RumhReChar;
typedef struct {
    RumhReChar* s; int n; long byte_len; int notbol;
    long best_end; regmatch_t best_caps[10]; long steps;
} RumhReCtx;
static int rumh_re_class_match(RumhReNode* nd,long cp){
    int hit=0;
    for(int i=0;i<nd->nranges;i++)
        if(cp>=nd->ranges[i][0]&&cp<=nd->ranges[i][1]) hit=1;
    if(!hit&&nd->posix_mask){
        int alpha=(cp<128&&isalpha((int)cp))||cp>=0x80;
        int digit=(cp>='0'&&cp<='9')||(cp>=0x660&&cp<=0x669)||
                  (cp>=0x6F0&&cp<=0x6F9);
        int vals[12];
        vals[0]=alpha; vals[1]=digit; vals[2]=alpha||digit;
        vals[3]=(cp==' '||cp=='\t'||cp=='\n'||cp=='\r'||cp=='\f'||cp=='\v');
        vals[4]=(cp<128&&isupper((int)cp));
        vals[5]=(cp<128&&islower((int)cp));
        vals[6]=(cp<128&&ispunct((int)cp));
        vals[7]=(cp<32||cp==127);
        vals[8]=(cp>=32&&cp!=127);
        vals[9]=(cp>32&&cp!=127);
        vals[10]=digit||(cp>='a'&&cp<='f')||(cp>='A'&&cp<='F');
        vals[11]=(cp==' '||cp=='\t');
        for(int i=0;i<12;i++)
            if((nd->posix_mask&(1u<<i))&&vals[i]) hit=1;
    }
    return nd->neg?!hit:hit;
}
typedef void (*RumhReCont)(RumhReCtx*,int,regmatch_t*,void*);
static void rumh_re_match_node(RumhReCtx* cx,RumhReNode* nd,int pos,
                               regmatch_t* caps,RumhReCont cont,void* arg);
typedef struct { RumhReNode* seq; int idx; RumhReCont cont; void* arg; }
    RumhReSeqCont;
static void rumh_re_seq_cont(RumhReCtx* cx,int pos,regmatch_t* caps,void* a){
    RumhReSeqCont* sc=(RumhReSeqCont*)a;
    if(sc->idx>=sc->seq->nkids){ sc->cont(cx,pos,caps,sc->arg); return; }
    RumhReSeqCont next={sc->seq,sc->idx+1,sc->cont,sc->arg};
    rumh_re_match_node(cx,sc->seq->kids[sc->idx],pos,caps,
                       rumh_re_seq_cont,&next);
}
typedef struct { RumhReNode* rep; int count; int prev_pos;
                 RumhReCont cont; void* arg; } RumhReRepCont;
static void rumh_re_rep_more(RumhReCtx* cx,int pos,regmatch_t* caps,void* a){
    RumhReRepCont* rc=(RumhReRepCont*)a;
    if(pos==rc->prev_pos){ /* تقدم فارغ: الباقي فارغ أيضاً */
        rc->cont(cx,pos,caps,rc->arg);
        return;
    }
    if(rc->rep->max<0||rc->count<rc->rep->max){
        RumhReRepCont next={rc->rep,rc->count+1,pos,rc->cont,rc->arg};
        rumh_re_match_node(cx,rc->rep->kids[0],pos,caps,
                           rumh_re_rep_more,&next);
    }
    if(rc->count>=rc->rep->min) rc->cont(cx,pos,caps,rc->arg);
}
typedef struct { int g; long start_off; regmatch_t saved;
                 RumhReCont cont; void* arg; } RumhReGroupCont;
static void rumh_re_group_cont(RumhReCtx* cx,int pos,regmatch_t* caps,void* a){
    RumhReGroupCont* gc=(RumhReGroupCont*)a;
    long end_off=(pos<cx->n)?cx->s[pos].off:cx->byte_len;
    if(gc->g<10){
        caps[gc->g].rm_so=gc->start_off;
        caps[gc->g].rm_eo=end_off;
    }
    gc->cont(cx,pos,caps,gc->arg);
    if(gc->g<10) caps[gc->g]=gc->saved;
}
static void rumh_re_match_node(RumhReCtx* cx,RumhReNode* nd,int pos,
                               regmatch_t* caps,RumhReCont cont,void* arg){
    if(++cx->steps>4000000) return;
    switch(nd->kind){
    case 0:
        if(pos<cx->n&&cx->s[pos].cp==nd->cp) cont(cx,pos+1,caps,arg);
        break;
    case 1:
        if(pos<cx->n) cont(cx,pos+1,caps,arg);
        break;
    case 2:
        if(pos<cx->n&&rumh_re_class_match(nd,cx->s[pos].cp))
            cont(cx,pos+1,caps,arg);
        break;
    case 3:
        if(pos==0&&!cx->notbol) cont(cx,pos,caps,arg);
        break;
    case 4:
        if(pos==cx->n) cont(cx,pos,caps,arg);
        break;
    case 5: {
        RumhReGroupCont gc;
        gc.g=nd->group;
        gc.start_off=(pos<cx->n)?cx->s[pos].off:cx->byte_len;
        gc.saved=(gc.g<10)?caps[gc.g]:(regmatch_t){-1,-1};
        gc.cont=cont; gc.arg=arg;
        rumh_re_match_node(cx,nd->kids[0],pos,caps,rumh_re_group_cont,&gc);
        break;
    }
    case 6:
        for(int i=0;i<nd->nkids;i++)
            rumh_re_match_node(cx,nd->kids[i],pos,caps,cont,arg);
        break;
    case 7: {
        RumhReSeqCont sc={nd,0,cont,arg};
        rumh_re_seq_cont(cx,pos,caps,&sc);
        break;
    }
    case 8:
        if(nd->min==0) cont(cx,pos,caps,arg);
        if(nd->max!=0){
            RumhReRepCont rc={nd,1,pos,cont,arg};
            rumh_re_match_node(cx,nd->kids[0],pos,caps,
                               rumh_re_rep_more,&rc);
        }
        break;
    }
}
typedef struct { long start_off; } RumhReRecord;
static void rumh_re_record(RumhReCtx* cx,int pos,regmatch_t* caps,void* a){
    RumhReRecord* rec=(RumhReRecord*)a;
    long end_off=(pos<cx->n)?cx->s[pos].off:cx->byte_len;
    if(end_off>cx->best_end){
        cx->best_end=end_off;
        for(int i=0;i<10;i++) cx->best_caps[i]=caps[i];
        cx->best_caps[0].rm_so=rec->start_off;
        cx->best_caps[0].rm_eo=end_off;
    }
}
static int rumh_regexec(const regex_t* re,const char* str,size_t nmatch,
                        regmatch_t* pmatch,int flags){
    long start_bound=0, end_bound=(long)strlen(str);
    if((flags&REG_STARTEND)&&nmatch>0){
        start_bound=pmatch[0].rm_so;
        end_bound=pmatch[0].rm_eo;
    }
    int cap=64,n=0;
    RumhReChar* chars=(RumhReChar*)malloc((size_t)cap*sizeof(RumhReChar));
    long off=0;
    while(off<end_bound){
        long adv; long cp=rumh_re_decode(str+off,&adv);
        if(n>=cap){ cap*=2;
            chars=(RumhReChar*)realloc(chars,(size_t)cap*sizeof(RumhReChar)); }
        chars[n].cp=cp; chars[n].off=off; n++;
        off+=adv;
    }
    RumhReCtx cx; memset(&cx,0,sizeof cx);
    cx.s=chars; cx.n=n; cx.byte_len=end_bound;
    cx.notbol=(flags&REG_NOTBOL)!=0;
    cx.best_end=-1;
    int start_idx=0;
    while(start_idx<n&&chars[start_idx].off<start_bound) start_idx++;
    int found=0;
    for(int i=start_idx;i<=n;i++){
        regmatch_t caps[10];
        for(int j=0;j<10;j++){ caps[j].rm_so=-1; caps[j].rm_eo=-1; }
        cx.best_end=-1;
        RumhReRecord rec;
        rec.start_off=(i<n)?chars[i].off:end_bound;
        rumh_re_match_node(&cx,re->root,i,caps,rumh_re_record,&rec);
        if(cx.best_end>=0){
            found=1;
            for(size_t j=0;j<nmatch&&j<10;j++) pmatch[j]=cx.best_caps[j];
            for(size_t j=10;j<nmatch;j++){
                pmatch[j].rm_so=-1; pmatch[j].rm_eo=-1;
            }
            break;
        }
        if(cx.steps>4000000) break;
    }
    free(chars);
    return found?0:1;
}
#define regexec(r,s,n,p,f) rumh_regexec(r,s,n,p,f)

#else
#include <dlfcn.h>
#include <netdb.h>
#include <sys/socket.h>
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <regex.h>
static int rumh_sock_close_fd(int fd){ return fd>=0?close(fd):-1; }
static void rumh_set_sock_timeout(int fd,int sec){
    struct timeval tv; tv.tv_sec=sec; tv.tv_usec=0;
    setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv);
    setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof tv);
}
#endif

/* جمع قمامة: Boehm GC تُفتح وقت التشغيل بـdlopen إن وُجدت (libgc.so.1)،
   فتُحرَّر القيم غير المستعملة في البرامج الطويلة والبوتات؛ بلا libgc
   يرجع التخصيص العادي. RUMH_NO_GC يعطّلها. */
static void* (*p_gc_malloc)(size_t);
static void* (*p_gc_malloc_atomic)(size_t);
static void* (*p_gc_realloc)(void*,size_t);
static void (*p_gc_free)(void*);
static void* (*p_gc_base)(void*);
static int gc_state; /*0 لم تُفحص 1 تعمل 2 معطلة*/
/* ملف تنفيذي ثابت (-static) ينهار إن فتح libgc بـdlopen (Boehm لا
   يجد مقطع بياناته)؛ نكتشفه بغياب PT_INTERP في ترويسة ELF ونتخطى
   جمع القمامة فيه — التخصيص العادي يعمل. */
static int is_static_executable(void){
#ifdef _WIN32
    return 0; /* لا /proc؛ جمع القمامة اختياري أصلاً */
#else
    FILE* f=fopen("/proc/self/exe","rb");
    if(!f) return 0;
    unsigned char eh[64];
    size_t got=fread(eh,1,sizeof eh,f);
    if(got<52||eh[0]!=0x7f||eh[1]!='E'||eh[2]!='L'||eh[3]!='F'){
        fclose(f); return 0; }
    int is64=eh[4]==2;
    /* التهيئة واجبة: memcpy يكتب بايتين فقط في unsigned،
       وبقيته قمامة مكدس عند -O0 فتُكشف الثبات خطأً وتمنع
       الواجهة والربط وجمع القمامة في ملف ديناميكي. */
    unsigned long long phoff=0; unsigned phentsize=0,phnum=0;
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
#endif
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
/* مؤشر داخل صورة البرنامج التنفيذية (نص حرفي ثابت): لا يُحرَّر
   ولا يُعاد تخصيصه، ويُشارَك كما هو بدل نسخه في كل تقييم —
   بلا libgc كان نسخ الحرفيات في كل مقارنة يراكم مئات الميغابايت
   في المترجم الذاتي (مرادف_ص وحدها آلاف المقارنات لكل رمز). */
#ifdef _WIN32
static int rumh_in_image(const void* p){
    MEMORY_BASIC_INFORMATION mbi;
    if(!VirtualQuery(p,&mbi,sizeof mbi)) return 0;
    return mbi.Type==MEM_IMAGE;
}
#else
extern char __executable_start;
static char rumh_image_end_marker;
static int rumh_in_image(const void* p){
    return (const char*)p>=&__executable_start
        && (const char*)p<&rumh_image_end_marker;
}
#endif
static void* rumh_realloc(void* p,size_t n){
    if(p&&rumh_in_image(p)){ void* q=rumh_malloc(n);
        if(q)memcpy(q,p,n); return q; }
    gc_init_once();
    if(gc_state==1){ if(!p) return p_gc_malloc(n); if(p_gc_base(p)) return p_gc_realloc(p,n); }
    return realloc(p,n);
}

static void rumh_free(void* p){
    if(!p||rumh_in_image(p)) return; gc_init_once();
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
/* index: فهرس تجزئة كسول للخرائط الكبيرة (موضع+1، وصفر خانة
   فارغة)؛ index_cap قوة للعدد 2 عند الصلاحية، وسالبٌ بمقدار
   السعة عند الإبطال (التخصيص يبقى لإعادة الاستعمال)، وصفر قبل
   أول بناء. كل إنشاءات Map مصفّرة (calloc أو {0}) فتبدأ بلا فهرس. */
typedef struct { char** keys; Value* vals; int len, cap;
                 int* index; int index_cap; } Map;

struct Value {
    int type; /*0 nil 1 bool 2 int 3 double 4 string 5 list 6 card 7 object 8 class 9 function 10 undef 11 rope 12 task 13 generator*/
    union { long long i; double d; char* s; List* list; Map* map;
            Rope* rope; Task* task; Gen* gen; };
    RumhClass* klass;
    RumhFn fn; Env* closure; int nparams; int is_gen;
};
/* مهمة متوازية: عملية فرعية (fork) تنفذ دالة وترجع نتيجتها عبر أنبوب */
struct Task { long pid; int fd; int done; int has_result;
                      Value result; char* err;
                      /* Windows: لا fork، فالمهمة مؤجلة لطلب النتيجة */
                      int deferred; Env* env; char* name;
                      Value args[64]; int nargs; int line; };
/* مولد كسول: عملية فرعية (fork) تنفذ جسم الدالة المولدة وتتوقف عند
   كل «أعط» منتظرة طلب «التالي» عبر أنبوبين؛ الجسم لا يبدأ أصلاً قبل
   أول طلب، فمولد لا نهائي يعمل ما دمت تأخذ منه قيماً محدودة.
   القيم تُمرَّر JSON كما في المهام (أعداد/نصوص/قوائم/بطاقات). */
struct Gen { long pid; int rfd; int wfd; int done;
             pthread_t th; int threaded; };
/* بيئة: أول اسمين داخل البنية نفسها (الوسائط والمحليات القليلة هي
   الحالة الشائعة في نداءات الدوال) فلا تخصيصات إضافية لكل نداء؛
   ما زاد يذهب لخريطة فائض تُخصَّص عند الحاجة فقط. */
#define ENV_INLINE 2
struct Env { Env* parent; int nvars; int captured; char* ikeys[ENV_INLINE];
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
static _Thread_local jmp_buf* try_stack[256];
static _Thread_local int try_depth;

static char* xstrdup(const char* s){ size_t n=strlen(s)+1; char* p=rumh_malloc_atomic(n); memcpy(p,s,n); return p; }
/* منشئات القيم لا تُضمَّن (noinline) عمداً: تضمينها عند clang -O1
   فأعلى يجعل المترجم يفكك Value إلى حقول في السجلات (SROA)،
   فتختفي مؤشرات حية عن جذور جامع القمامة المحافظ Boehm أثناء
   التخصيصات، فيجمع كائنات ما تزال مستعملة وينكسر التنفيذ
   (المنفّذ الذاتي المبني بـclang -O1/-O2 أخطأ في برنامج تعلم
   آلي ودالة طويلة، ونجح بـgcc وclang -O0 وبلا جمع قمامة؛
   قيس وحُسم في 2026-12-28). منع التضمين يجبر القيمة على
   التجسيد كاملة في ذاكرة المكدس الممسوحة عند ولادتها، وهو
   أرخص من تعطيل جمع القمامة أو التضمين كله. */
#if defined(__GNUC__) || defined(__clang__)
#define RUMH_NOINLINE __attribute__((noinline))
#else
#define RUMH_NOINLINE
#endif
static RUMH_NOINLINE Value v_nil(void){ Value v={0}; v.type=0; return v; }
static RUMH_NOINLINE Value v_bool(int b){ Value v={0}; v.type=1; v.i=!!b; return v; }
static RUMH_NOINLINE Value v_int(long long i){ Value v={0}; v.type=2; v.i=i; return v; }
static RUMH_NOINLINE Value v_double(double d){ Value v={0}; v.type=3; v.d=d; return v; }
static RUMH_NOINLINE Value v_str(const char* s){ Value v={0}; v.type=4;
    v.s=(s&&rumh_in_image(s))?(char*)s:xstrdup(s?s:""); return v; }
static RUMH_NOINLINE Value v_str_own(char* s){ Value v={0}; v.type=4; v.s=s; return v; }
/* قيمة «غير معرّفة بعد» لمحليات المؤشرات في المترجم: قراءتها ترجع
   لبحث البيئة (الخارجي أو خطأ عربي) كما قبل التحسين تماماً. */
static RUMH_NOINLINE Value v_undef(void){ Value v={0}; v.type=10; return v; }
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
static RUMH_NOINLINE Value v_rope(Value a,Value b){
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

static _Thread_local char rumh_last_error[1024];
static _Thread_local int rumh_last_error_line;
static void rumh_error(int line, const char* msg){
    snprintf(rumh_last_error,sizeof rumh_last_error,"%s",msg);
    rumh_last_error_line=line;
    if(try_depth>0){ try_depth--; longjmp(*try_stack[try_depth],1); }
    fprintf(stderr,"خطأ في السطر %d: %s\n",line,msg);
    exit(1);
}
/* اسم نوع القيمة بالعربية لرسائل خطأ المبتدئ: الخطأ يقول ماذا
   أعطى فعلاً لا المطلوب وحده. */
static const char* rumh_type_name_ar(Value v){
    switch(v.type){
    case 0: return "لا شيء";
    case 1: return "قيمة منطقية";
    case 2: case 3: return "عدد";
    case 4: case 11: return "نص";
    case 5: return "قائمة";
    case 6: return "بطاقة";
    case 7: return "شيء من صنف";
    case 8: return "صنف";
    case 9: return "دالة";
    case 12: return "مهمة";
    case 13: return "مولد";
    default: return "قيمة أخرى"; }
}
static void rumh_need_error(int line,const char* need,Value got){
    char buf[512];
    snprintf(buf,sizeof buf,"%s، لكن القيمة التي أعطيتها %s.",
             need,rumh_type_name_ar(got));
    rumh_error(line,buf);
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
static struct { const char* ptr; const char* interned; } intern_ptr_cache[256];
static int name_is_literal(const char* s){ return rumh_in_image(s); }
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
/* فهرس تجزئة للخرائط الكبيرة: بحث البيئة/البطاقات بالاسم كان
   خطياً بمقارنة مؤشرات مداخلة، وهو أغلب زمن المترجم الذاتي
   (بيئة عامة وبطاقات بمئات الأسماء). keys/vals وترتيبهما
   الظاهر لا يتغيران؛ الفهرس جانباً فقط ويُبنى كسولاً عند
   بلوغ العتبة، ويُبطَل عند أي تعديل يتجاوز map_set. */
#define MAP_INDEX_MIN 24
static unsigned map_key_hash(const char* key){
    /* المفتاح مؤشر مداخل محاذى؛ خلط ضربي يوزّع العناوين
       المتتابعة من المخصّص على الخانات بانتظام */
    uintptr_t x=(uintptr_t)key>>4;
    x*=(uintptr_t)0x9E3779B97F4A7C15ull; x^=x>>29;
    return (unsigned)x;
}
static void map_index_invalidate(Map* m){
    if(m->index_cap>0) m->index_cap=-m->index_cap;
}
static void map_index_put(Map* m,int pos){
    unsigned mask=(unsigned)m->index_cap-1;
    unsigned i=map_key_hash(m->keys[pos])&mask;
    while(m->index[i]) i=(i+1)&mask;
    m->index[i]=pos+1;
}
static void map_index_rebuild(Map* m,int want_cap){
    int cap=64;
    while(cap<want_cap||m->len*10>cap*7) cap*=2;
    if(cap!=(m->index_cap<0?-m->index_cap:m->index_cap)){
        free(m->index); m->index=calloc(cap,sizeof(int));
    } else memset(m->index,0,(size_t)cap*sizeof(int));
    m->index_cap=cap;
    for(int i=0;i<m->len;i++) map_index_put(m,i);
}
/* موضع المفتاح المداخل أو -1؛ يبني الفهرس كسولاً عند الحاجة */
static int map_find_pos(Map* m,const char* key){
    if(m->index_cap<=0&&m->len>=MAP_INDEX_MIN)
        map_index_rebuild(m,-m->index_cap);
    if(m->index_cap>0){
        unsigned mask=(unsigned)m->index_cap-1;
        unsigned i=map_key_hash(key)&mask;
        while(m->index[i]){
            int pos=m->index[i]-1;
            if(m->keys[pos]==key) return pos;
            i=(i+1)&mask;
        }
        return -1;
    }
    for(int i=0;i<m->len;i++) if(m->keys[i]==key) return i;
    return -1;
}
static void map_set(Map* m,const char* k,Value v){
    const char* key=intern_cached(k,1);
    int pos=map_find_pos(m,key);
    if(pos>=0){ m->vals[pos]=v; return; }
    if(m->len>=m->cap){ m->cap=m->cap?m->cap*2:8;
        m->keys=realloc(m->keys,m->cap*sizeof(char*));
        m->vals=realloc(m->vals,m->cap*sizeof(Value)); }
    m->keys[m->len]=(char*)key; m->vals[m->len]=v; m->len++;
    if(m->index_cap>0){
        if(m->len*10>m->index_cap*7)
            map_index_rebuild(m,m->index_cap*2);
        else map_index_put(m,m->len-1);
    } else if(m->len>=MAP_INDEX_MIN)
        map_index_rebuild(m,-m->index_cap);
}
static int map_get_key(Map* m,const char* key,Value* out){
    int pos=map_find_pos(m,key);
    if(pos<0) return 0;
    *out=m->vals[pos]; return 1;
}
static int map_get(Map* m,const char* k,Value* out){
    const char* key=intern_cached(k,0);
    if(!key) return 0; /* كل مفاتيح الخرائط مداخلة، فغير المداخل غائب */
    return map_get_key(m,key,out);
}
/* بيئات النداءات تُعاد لقائمة حرة عند رجوع الدالة ما لم تلتقطها
   دالة قيمة (إغلاق): بلا libgc كان كل نداء يترك بيئته في الذاكرة
   للأبد، والمحلل الذاتي ينادي ملايين المرات فيراكم مئات الميغا. */
static Env* env_free_list;
static Env* env_new(Env* parent){
    Env* e=env_free_list;
    if(e){ env_free_list=e->parent; }
    else { e=malloc(sizeof(Env)); e->overflow=NULL; }
    e->parent=parent; e->nvars=0; e->captured=0;
    if(e->overflow){ e->overflow->len=0;
        map_index_invalidate(e->overflow); }
    memset(e->ikeys,0,sizeof e->ikeys); return e; }
static void env_capture(Env* e){ for(;e;e=e->parent) e->captured=1; }
static void env_release(Env* e){
    if(!e||e==global_env||e->captured) return;
    e->nvars=0; if(e->overflow){ e->overflow->len=0;
        map_index_invalidate(e->overflow); }
    memset(e->ikeys,0,sizeof e->ikeys);
    e->parent=env_free_list; env_free_list=e; }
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
/* أقرب اسم معرّف لاسم غير معروف (مسافة تحرير على الحروف لا
   البايتات)، لاقتراح «هل تقصد؟» عند خطأ إملائي قريب. الأسماء
   الداخلية بشرطة سفلية لا تُقترح. يعيد NULL إن لم يقترب شيء. */
static int rumh_utf8_cps(const char* s,unsigned int* out,int cap){
    int n=0; const unsigned char* p=(const unsigned char*)s;
    while(*p&&n<cap){ unsigned int c=*p; int len=1;
        if(c>=0xF0){c&=7;len=4;} else if(c>=0xE0){c&=15;len=3;}
        else if(c>=0xC0){c&=31;len=2;}
        for(int i=1;i<len;i++){ if((p[i]&0xC0)!=0x80){len=1;c=*p;break;}
            c=(c<<6)|(p[i]&63); }
        out[n++]=c; p+=len; }
    return n;
}
static int rumh_edit_distance(const char* a,const char* b){
    unsigned int ca[48],cb[48];
    int na=rumh_utf8_cps(a,ca,48), nb=rumh_utf8_cps(b,cb,48);
    int prev[49],cur[49];
    for(int j=0;j<=nb;j++) prev[j]=j;
    for(int i=1;i<=na;i++){ cur[0]=i;
        for(int j=1;j<=nb;j++){ int cost=ca[i-1]==cb[j-1]?0:1;
            int d=prev[j]+1; if(cur[j-1]+1<d)d=cur[j-1]+1;
            if(prev[j-1]+cost<d)d=prev[j-1]+cost; cur[j]=d; }
        for(int j=0;j<=nb;j++) prev[j]=cur[j]; }
    return prev[nb];
}
static const char* rumh_closest_name(Env* e,const char* name,
                                     const char* hints){
    static char best_buf[256]; const char* best=NULL;
    int best_d=3; /* نقترح عند مسافة 1 أو 2 */
    for(Env* c=e;c;c=c->parent){
        for(int i=0;i<c->nvars;i++){ const char* k=c->ikeys[i];
            if(!k||strchr(k,'_')||!strcmp(k,name)) continue;
            int d=rumh_edit_distance(name,k);
            if(d<best_d){best_d=d;best=k;} }
        if(c->overflow) for(int i=0;i<c->overflow->len;i++){
            const char* k=c->overflow->keys[i];
            if(!k||strchr(k,'_')||!strcmp(k,name)) continue;
            int d=rumh_edit_distance(name,k);
            if(d<best_d){best_d=d;best=k;} }
    }
    /* أسماء الخانات المحلية لا تسكن البيئة؛ المترجم يمررها
       مفصولة بـ\1 لتُقترح أيضاً */
    if(hints){ const char* p=hints;
        while(*p){ const char* sep=strchr(p,'\1');
            int len=sep?(int)(sep-p):(int)strlen(p);
            if(len>0&&len<255){ char cand[256];
                memcpy(cand,p,len); cand[len]=0;
                if(!strchr(cand,'_')&&strcmp(cand,name)){
                    int d=rumh_edit_distance(name,cand);
                    if(d<best_d){best_d=d;
                        snprintf(best_buf,sizeof best_buf,"%s",cand);
                        best=best_buf;} } }
            if(!sep) break; p=sep+1; } }
    return best;
}
static Value env_get_hint(Env* e,const char* name,int line,
                          const char* hints){
    const char* key=intern_cached(name,0);
    if(key) for(Env* c=e;c;c=c->parent){ Value v;
        if(env_lookup_key(c,key,&v)) return v; }
    /* حلّ أل: التحديث يجد تحديث والعكس */
    char alt[256];
    if(!strncmp(name,"ال",4)&&name[4]) snprintf(alt,sizeof alt,"%s",name+4);
    else snprintf(alt,sizeof alt,"ال%s",name);
    key=intern_cached(alt,0);
    if(key) for(Env* c=e;c;c=c->parent){ Value v;
        if(env_lookup_key(c,key,&v)) return v; }
    char buf[512]; const char* close=rumh_closest_name(e,name,hints);
    if(close) snprintf(buf,sizeof buf,"لا أعرف الاسم «%s». هل تقصد «%s»؟ إن لم يكن هو، أضف متغيراً باسم «%s» أولاً قبل أن تستعمله.",name,close,name);
    else snprintf(buf,sizeof buf,"لا أعرف الاسم «%s». أضف متغيراً باسم «%s» أولاً قبل أن تستعمله.",name,name);
    rumh_error(line,buf); return v_nil();
}
static Value env_get(Env* e,const char* name,int line){
    return env_get_hint(e,name,line,NULL);
}
static Value* env_slot_ptr(Env* e,const char* key){
    for(int i=0;i<e->nvars;i++) if(e->ikeys[i]==key) return &e->ivals[i];
    if(e->overflow){ int pos=map_find_pos(e->overflow,key);
        if(pos>=0) return &e->overflow->vals[pos]; }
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
/* حدّا «لكل س من … إلى …»: بلا فحص يقرأ as_double مؤشر
   النص/القائمة عدداً ضخماً من الاتحاد فلا تنتهي الحلقة
   أبداً (تعليق)، والقيمة المنطقية تمرّ 1 صامتة. الفحص
   هنا يسمّي الحد ونوع ما أُعطي، مطابقاً للمفسّر. */
static double rumh_loop_bound(int line,Value v,int is_start){
    if(v.type==1||!is_num(v)){ /* type 1 قيمة منطقية، ليست عدداً هنا */
        char buf[512];
        snprintf(buf,sizeof buf,
            "حدّا التكرار يحتاجان إلى عددين، لكن حد %s الذي أعطيته %s.",
            is_start?"البداية":"النهاية",rumh_type_name_ar(v));
        rumh_error(line,buf);
    }
    return as_double(v);
}
/* عدد مرات «كرر … مرات»: نفس سبب حدّي التكرار، بلا فحص
   يقرأ as_double مؤشر النص/القائمة عدداً ضخماً فلا تنتهي
   الحلقة، والقيمة المنطقية تمرّ 1 صامتة. الفحص يسمّي
   نوع ما أُعطي، مطابقاً للمفسّر. */
static long long rumh_repeat_count(int line,Value v){
    if(v.type==1||!is_num(v)){ /* type 1 قيمة منطقية، ليست عدداً هنا */
        char buf[512];
        snprintf(buf,sizeof buf,
            "عدد مرات التكرار يجب أن يكون عدداً، لكن الذي أعطيته %s.",
            rumh_type_name_ar(v));
        rumh_error(line,buf);
    }
    if(as_double(v)<0){ /* السالب كان يمرّ صفر مرات صامتاً */
        char buf[512];
        snprintf(buf,sizeof buf,
            "عدد مرات التكرار يجب أن يكون عدداً غير سالب، لكن الذي أعطيته %g، وهو سالب.",
            as_double(v));
        rumh_error(line,buf);
    }
    if(as_double(v)!=floor(as_double(v))){ /* الكسر كان يُقتطع صامتاً */
        char buf[512];
        snprintf(buf,sizeof buf,
            "عدد مرات التكرار يجب أن يكون عدداً بلا كسر، لكن الذي أعطيته %g، وفيه كسر.",
            as_double(v));
        rumh_error(line,buf);
    }
    return (long long)as_double(v);
}
/* رمز خروج «أنهِ برمز …»: الكسري كان يُقتطع صامتاً
   (2.5 تصير 2) والمنطقي يمرّ 1، والنصي يقرأ as_double
   مؤشره عدداً. الفحص يسمّي نوع ما أُعطي أو كسره،
   مطابقاً للمفسّر. */
static int rumh_exit_code(int line,Value v){
    if(v.type==1||!is_num(v)){ /* type 1 قيمة منطقية، ليست عدداً هنا */
        char buf[512];
        snprintf(buf,sizeof buf,
            "رمز الخروج يجب أن يكون عدداً، لكن الذي أعطيته %s.",
            rumh_type_name_ar(v));
        rumh_error(line,buf);
    }
    if(as_double(v)!=floor(as_double(v))){ /* الكسر كان يُقتطع صامتاً */
        char buf[512];
        snprintf(buf,sizeof buf,
            "رمز الخروج يجب أن يكون عدداً بلا كسر، لكن الذي أعطيته %g، وفيه كسر.",
            as_double(v));
        rumh_error(line,buf);
    }
    return (int)as_double(v);
}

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
static int rumh_default_color=0;
static int rumh_color_enabled(void){
    if(getenv("NO_COLOR")) return 0;
    const char* f=getenv("RUMH_COLOR");
    if(f&&f[0]=='1') return 1;
    return isatty(1);
}
static void rumh_set_color(int code){ rumh_default_color=code; }
static void rumh_print_color(int line,int code,int nargs,...){
    (void)line; va_list ap; va_start(ap,nargs);
    int on=rumh_color_enabled()&&code>0;
    if(on) printf("\033[%dm",code);
    for(int i=0;i<nargs;i++){ Value v=va_arg(ap,Value);
        char* s=value_to_string(v); printf("%s%s",i?" ":"",s); free(s); }
    va_end(ap); if(on) printf("\033[0m"); printf("\n"); fflush(stdout);
}
static void rumh_print(int line,int nargs,...){
    (void)line; va_list ap; va_start(ap,nargs);
    int on=rumh_color_enabled()&&rumh_default_color>0;
    if(on) printf("\033[%dm",rumh_default_color);
    for(int i=0;i<nargs;i++){ Value v=va_arg(ap,Value);
        char* s=value_to_string(v); printf("%s%s",i?" ":"",s); free(s); }
    va_end(ap); if(on) printf("\033[0m"); printf("\n"); fflush(stdout);
}
static void rumh_print_err(int line,int nargs,...){
    (void)line; va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs;i++){ Value v=va_arg(ap,Value);
        char* s=value_to_string(v); fprintf(stderr,"%s%s",i?" ":"",s); free(s); }
    va_end(ap); fprintf(stderr,"\n"); fflush(stderr);
}
static Value rumh_raise(int line,Value v){
    char* s=value_to_string(v); rumh_error(line,s); return v_nil(); }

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
            e->overflow->len--;
            map_index_invalidate(e->overflow); return; }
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
                rumh_error(line,"قوس في نص التنسيق لم يُغلق: اكتب {} أو {1}، و{{ لقوس حرفي."); }
            if(idx>=nargs){ free(f); free(out);
                rumh_error(line,"وسائط «نسّق» لا تكفي لمواضع {} في النص."); }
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
    /* المنطقي (type 1) لا يساوي عدداً: صحيح ليست 1 */
    if((a.type==1)!=(b.type==1)) return 0;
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
    /* ترتيب المنطقي أو مقارنته بعدد خطأ عربي لا نتيجة صامتة */
    if(a.type!=1&&b.type!=1&&is_num(a)&&is_num(b)){ double x=as_double(a),y=as_double(b); return x<y?-1:x>y?1:0; }
    if(is_str(a)&&is_str(b)) return strcmp(str_cstr(a),str_cstr(b));
    { char buf[256]; snprintf(buf,sizeof buf,"لا يمكن مقارنة «%s» بـ«%s». قارن عدداً بعدد أو نصاً بنص.",rumh_type_name_ar(a),rumh_type_name_ar(b)); rumh_error(line,buf); } return 0;
}
/* هروب HTML لأجزاء «صفحة»: قيمة من مستخدم لا تُحقن وسماً (XSS) */
static Value rumh_html_escape(Value v){
    char* s=value_to_string(v);
    size_t cap=strlen(s)*6+1,len=0; char* out=malloc(cap);
    for(size_t i=0;s[i];i++){
        const char* rep=NULL;
        if(s[i]=='&')rep="&amp;"; else if(s[i]=='<')rep="&lt;";
        else if(s[i]=='>')rep="&gt;"; else if(s[i]=='"')rep="&quot;";
        if(rep){ size_t rl=strlen(rep); memcpy(out+len,rep,rl); len+=rl; }
        else out[len++]=s[i];
    }
    out[len]=0; free(s); return v_str_own(out);
}
static Value rumh_binop(int line,const char* op,Value a,Value b){
    /* مسار سريع: عددان صحيحان وعملية من حرف واحد (الحالة الشائعة) */
    if(a.type==2&&b.type==2&&op[1]==0){
        switch(op[0]){
        case '+': return v_int(a.i+b.i);
        case '-': return v_int(a.i-b.i);
        case '*': return v_int(a.i*b.i);
        case '/': if(b.i==0)rumh_error(line,"لا يمكن القسمة على صفر.");
                  return v_double((double)a.i/(double)b.i);
        case '%': if(b.i==0)rumh_error(line,"لا يمكن القسمة على صفر.");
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
        Value r={0}; r.type=5; r.list=calloc(1,sizeof(List));
        for(int i=0;i<a.list->len;i++){ if(r.list->len>=r.list->cap){r.list->cap=r.list->cap?r.list->cap*2:8;r.list->items=realloc(r.list->items,r.list->cap*sizeof(Value));} r.list->items[r.list->len++]=a.list->items[i]; }
        for(int i=0;i<b.list->len;i++){ if(r.list->len>=r.list->cap){r.list->cap=r.list->cap?r.list->cap*2:8;r.list->items=realloc(r.list->items,r.list->cap*sizeof(Value));} r.list->items[r.list->len++]=b.list->items[i]; }
        return r;
    }
    /* القيمة المنطقية ليست عدداً هنا: كانت تمرّ 1 صامتة
       في الأصلي وحده ويرفضها المفسّر */
    if(a.type==1||b.type==1||!is_num(a)||!is_num(b)){ char buf[384]; snprintf(buf,sizeof buf,"العملية تحتاج إلى أعداد، لكن أحد طرفيها %s. إذا أردت أن تصل نصاً استعمل «زائد» مع نص في أحد الطرفين.",rumh_type_name_ar((a.type==1||!is_num(a))?a:b)); rumh_error(line,buf); }
    double x=as_double(a),y=as_double(b);
    int both_int=(a.type!=3&&b.type!=3);
    if(!strcmp(op,"+")) return both_int?v_int(a.i+b.i):v_double(x+y);
    if(!strcmp(op,"-")) return both_int?v_int(a.i-b.i):v_double(x-y);
    if(!strcmp(op,"*")) return both_int?v_int(a.i*b.i):v_double(x*y);
    if(!strcmp(op,"/")){ if(y==0)rumh_error(line,"لا يمكن القسمة على صفر."); return v_double(x/y); }
    if(!strcmp(op,"%")){ if(y==0)rumh_error(line,"لا يمكن القسمة على صفر.");
        return both_int?v_int(((a.i%b.i)+b.i)%b.i):v_double(fmod(x,y)); }
    if(!strcmp(op,"**")){
        /* أس بلا ناتج حقيقي أو أكبر من أن يُحفظ كان يمرّ
           صامتاً (-nan أو inf) ويختلف عن المفسّر */
        if(x<0&&y!=floor(y))rumh_error(line,"لا يمكن رفع عدد سالب إلى أس كسري، فالناتج ليس عدداً حقيقياً.");
        if(x==0&&y<0)rumh_error(line,"لا يمكن القسمة على صفر.");
        double r=pow(x,y);
        if(isinf(r))rumh_error(line,"ناتج الأس أكبر من أن يُحفظ في عدد.");
        return (both_int&&y>=0&&r==floor(r)&&fabs(r)<9e15)?v_int((long long)r):v_double(r); }
    rumh_error(line,"عملية مجهولة."); return v_nil();
}
static int contains_value(int line,Value container,Value item){
    /* البحث بخلط أنواع كان يرجع «خطأ» صامتاً فيظن المبتدئ
       أن القيمة غير موجودة؛ الآن خطأ محدد كما في المفسّر */
    if(is_str(container)){
        if(!is_str(item))rumh_need_error(line,
            "البحث داخل نص يحتاج إلى نص تبحث عنه",item);
        return strstr(str_cstr(container),str_cstr(item))!=NULL; }
    if(container.type==5){ for(int i=0;i<container.list->len;i++)
        if(values_equal(container.list->items[i],item))return 1; return 0; }
    if(container.type==6||container.type==7){
        if(!is_str(item))rumh_need_error(line,
            "البحث في بطاقة يحتاج إلى اسم معلومة نصي",item);
        Value t; return map_get(container.map,str_cstr(item),&t); }
    rumh_need_error(line,
        "البحث بـ«في» يحتاج إلى قائمة أو نص أو بطاقة تبحث فيها",
        container);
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
    if(!strcmp(op,"in")) return v_bool(contains_value(line,b,a));
    if(!strcmp(op,"not in")) return v_bool(!contains_value(line,b,a));
    if(!strcmp(op,"contains")) return v_bool(contains_value(line,a,b));
    int c=value_cmp(a,b,line);
    if(!strcmp(op,">"))return v_bool(c>0);
    if(!strcmp(op,"<"))return v_bool(c<0);
    if(!strcmp(op,">="))return v_bool(c>=0);
    if(!strcmp(op,"<="))return v_bool(c<=0);
    return v_bool(0);
}
static Value rumh_neg(int line,Value a){
    if(a.type==1||!is_num(a))rumh_need_error(line,"«ناقص» يحتاج إلى عدد",a);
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
    rumh_need_error(line,"«طول» يحتاج إلى نص أو قائمة أو بطاقة",v); return 0;
}
/* طول ما يُكرَّر عليه بـ«لكل»: نفس حساب الطول لكن رسالة الخطأ
   باسم «لكل» لا «طول» حتى لا يلتبس على المبتدئ مصدرها. */
static int rumh_iter_len(Value v,int line){
    if(is_str(v))return (int)str_cp(v);
    if(v.type==5)return v.list->len;
    if(v.type==6||v.type==7)return v.map->len;
    rumh_need_error(line,"«لكل» تحتاج إلى قائمة أو نص أو بطاقة",v);
    return 0;
}
static Value rumh_builtin(int line,const char* name,Value v){
    if(!strcmp(name,"len")) return v_int(rumh_len_int(v,line));
    if(!strcmp(name,"sum")){ if(v.type!=5)rumh_need_error(line,"«مجموع» يحتاج إلى قائمة أعداد",v);
        double s=0; int allint=1;
        for(int i=0;i<v.list->len;i++){ if(v.list->items[i].type==1||!is_num(v.list->items[i])){ char buf[256]; snprintf(buf,sizeof buf,"«مجموع» يحتاج إلى أعداد، لكن أحد عناصرها %s.",rumh_type_name_ar(v.list->items[i])); rumh_error(line,buf); }
            if(v.list->items[i].type==3)allint=0; s+=as_double(v.list->items[i]); }
        return allint?v_int((long long)s):v_double(s); }
    if(!strcmp(name,"avg")){ if(v.type!=5)rumh_need_error(line,"«متوسط» يحتاج إلى قائمة أعداد",v);
        if(v.list->len==0)rumh_error(line,"القائمة فارغة، فلا متوسط فيها بعد. أضف إليها أولاً.");
        double s=0;
        for(int i=0;i<v.list->len;i++){ if(v.list->items[i].type==1||!is_num(v.list->items[i])){ char buf[256]; snprintf(buf,sizeof buf,"«متوسط» يحتاج إلى أعداد، لكن أحد عناصرها %s.",rumh_type_name_ar(v.list->items[i])); rumh_error(line,buf); }
            s+=as_double(v.list->items[i]); }
        return v_double(s/v.list->len); }
    if(!strcmp(name,"max")||!strcmp(name,"min")){
        if(v.type!=5)rumh_need_error(line,!strcmp(name,"max")?"«الأكبر» يحتاج إلى قائمة غير فارغة":"«الأصغر» يحتاج إلى قائمة غير فارغة",v); if(v.list->len==0)rumh_error(line,"القائمة فارغة، فلا أكبر ولا أصغر فيها بعد.");
        Value best=v.list->items[0];
        for(int i=1;i<v.list->len;i++){ int c=value_cmp(v.list->items[i],best,line);
            if((!strcmp(name,"max")&&c>0)||(!strcmp(name,"min")&&c<0))best=v.list->items[i]; }
        return best; }
    if(!strcmp(name,"round")){ if(v.type==1||!is_num(v))rumh_need_error(line,"«تقريب» يحتاج إلى عدد",v);
        return v_int((long long)llround(as_double(v))); }
    if(!strcmp(name,"abs")){ if(v.type==1||!is_num(v))rumh_need_error(line,"«مطلق» يحتاج إلى عدد",v);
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
    /* القيمة المنطقية كانت تمرّ 1 هنا ويرفضها المفسّر،
       والكسري يُقتطع صامتاً (1.9 تصير 1) في الطبقتين */
    if(index.type==1||!is_num(index)){ char buf[256]; snprintf(buf,sizeof buf,"رقم العنصر يجب أن يكون عدداً، لكن الذي أعطيته %s.",rumh_type_name_ar(index)); rumh_error(line,buf); }
    if(as_double(index)!=floor(as_double(index))){ char buf[256]; snprintf(buf,sizeof buf,"رقم العنصر يجب أن يكون عدداً بلا كسر، لكن الذي أعطيته %g، وفيه كسر.",as_double(index)); rumh_error(line,buf); }
    long long idx=(long long)as_double(index);
    /* «آخر عنصر» من فارغ رقمه المحسوب صفر، والمشكلة الفراغ
       لا الترقيم، فالرسالة تسمّي الفراغ كما في «أول عنصر» */
    if(idx==0&&container.type==5&&container.list->len==0)
        rumh_error(line,"القائمة فارغة، فلا عنصر فيها بعد. أضف إليها أولاً.");
    if(idx==0&&is_str(container)&&utf8_len(str_cstr(container))==0)
        rumh_error(line,"النص فارغ، فلا حرف فيه بعد.");
    if(idx<1)rumh_error(line,"ترقيم العناصر يبدأ من 1.");
    if(container.type==5){ if(idx>container.list->len){
            char buf[256];
            if(container.list->len==0)
                snprintf(buf,sizeof buf,"طلبت العنصر %lld لكن القائمة فارغة، فلا عنصر فيها بعد. أضف إليها أولاً.",idx);
            else
                snprintf(buf,sizeof buf,"طلبت العنصر %lld من قائمة طولها %d. الترقيم يبدأ من 1، فآخر عنصر فيها هو %d.",idx,container.list->len,container.list->len);
            rumh_error(line,buf); }
        return container.list->items[idx-1]; }
    if(is_str(container)){ char* c=utf8_at(str_cstr(container),(int)idx-1);
        if(!c){ char buf[256]; int n=utf8_len(str_cstr(container));
            if(n==0)
                snprintf(buf,sizeof buf,"طلبت العنصر %lld لكن النص فارغ، فلا حرف فيه بعد.",idx);
            else
                snprintf(buf,sizeof buf,"طلبت العنصر %lld من نص طوله %d. الترقيم يبدأ من 1، فآخر حرف فيه هو %d.",idx,n,n);
            rumh_error(line,buf); } return v_str_own(c); }
    rumh_need_error(line,"العنصر المرقم يحتاج إلى قائمة أو نص",container); return v_nil();
}
static Value rumh_iter_item(Value it,int i,int line){
    if(it.type==5)return it.list->items[i];
    if(is_str(it)){ char* c=utf8_at(str_cstr(it),i); return v_str_own(c?c:xstrdup("")); }
    if(it.type==6||it.type==7)return v_str(it.map->keys[i]);
    rumh_need_error(line,"«لكل» تحتاج إلى قائمة أو نص أو بطاقة",it); return v_nil();
}
/* دوران متسلسل على نص بمؤشر متحرك: utf8_at من البداية في كل خطوة
   يجعل «لكل حرف في نص طويل» تربيعياً (88% من وقت ترجمة المترجم
   نفسه ذاتياً)، والمؤشر يجعله خطياً. النصوص لا تتغير، والمؤشر
   خاص بكل حلقة في الكود المولّد. */
static Value rumh_iter_item_cur(Value it,int i,const char** cur,int line){
    if(is_str(it)){
        const unsigned char* p=(const unsigned char*)
            (i==0||!*cur?str_cstr(it):*cur);
        if(!*p){ *cur=(const char*)p; return v_str(""); }
        const unsigned char* start=p; p++;
        while((*p&0xC0)==0x80)p++;
        *cur=(const char*)p;
        size_t n=(size_t)(p-start); char* r=malloc(n+1);
        memcpy(r,start,n); r[n]=0; return v_str_own(r);
    }
    return rumh_iter_item(it,i,line);
}
static void list_push(Value* lst,Value item){
    if(lst->list->len>=lst->list->cap){lst->list->cap=lst->list->cap?lst->list->cap*2:8;
        lst->list->items=realloc(lst->list->items,lst->list->cap*sizeof(Value));}
    lst->list->items[lst->list->len++]=item;
}
static void rumh_list_append(Env* e,int line,const char* name,Value item){
    Value v=env_get(e,name,line); if(v.type!=5)rumh_need_error(line,"«أضف» تحتاج إلى قائمة",v);
    list_push(&v,item);
}
static int rumh_map_delete_field(Map* m,const char* field);
static void rumh_delete_dynamic(int line,Value v,Value item){
    char* k=value_to_string(item);
    if(!rumh_map_delete_field(v.map,k)){
        char buf[512]; snprintf(buf,sizeof buf,
            "المعلومة «%s» غير موجودة في البطاقة. تأكد منها قبل الحذف.",k);
        free(k); rumh_error(line,buf); }
    free(k);
}
static void rumh_list_remove(Env* e,int line,const char* name,Value item){
    Value v=env_get(e,name,line);
    if(v.type==6||v.type==7){ rumh_delete_dynamic(line,v,item); return; }
    if(v.type!=5)rumh_need_error(line,"«احذف» تحتاج إلى قائمة",v);
    for(int i=0;i<v.list->len;i++) if(values_equal(v.list->items[i],item)){
        memmove(&v.list->items[i],&v.list->items[i+1],(v.list->len-i-1)*sizeof(Value));
        v.list->len--; return; }
    rumh_error(line,"القيمة غير موجودة في القائمة. تأكد منها قبل الحذف.");
}
static int cmp_values_qsort(const void* a,const void* b){
    Value x=*(const Value*)a,y=*(const Value*)b;
    if(is_num(x)&&is_num(y)){double d=as_double(x)-as_double(y);return d<0?-1:d>0?1:0;}
    if(is_str(x)&&is_str(y))return strcmp(str_cstr(x),str_cstr(y));
    return 0;
}
static void rumh_list_append_value(int line,Value v,Value item){
    if(v.type!=5)rumh_need_error(line,"«أضف» تحتاج إلى قائمة",v); list_push(&v,item); }
/* ضعه فيها: أضف آخر_قيمة إلى القائمة التي اسمها في آخر_اسم */
static void rumh_append_last(Env* e,int line){
    Value name_v=env_get(e,"آخر_اسم",line);
    if(!is_str(name_v)||!str_cstr(name_v)[0])
        rumh_error(line,"«ضعه فيها» تحتاج إلى قائمة عيّنتها قبل بـ«ضع».");
    char* name=value_to_string(name_v);
    Value target=env_get(e,name,line); free(name);
    if(target.type!=5)
        rumh_error(line,"آخر قائمة عيّنتها لم تعد قائمة لأضيف فيها.");
    list_push(&target,env_get(e,"آخر_قيمة",line));
}
static void rumh_list_remove_value(int line,Value v,Value item){
    if(v.type==6||v.type==7){ rumh_delete_dynamic(line,v,item); return; }
    if(v.type!=5)rumh_need_error(line,"«احذف» تحتاج إلى قائمة",v);
    for(int i=0;i<v.list->len;i++) if(values_equal(v.list->items[i],item)){
        memmove(&v.list->items[i],&v.list->items[i+1],(v.list->len-i-1)*sizeof(Value));
        v.list->len--; return; }
    rumh_error(line,"القيمة غير موجودة في القائمة. تأكد منها قبل الحذف."); }
/* الترتيب يتحقق قبل الفرز: المنطقي والمختلط خطأ عربي
   محدد كما في مقارنة الترتيب، لا بقاء صامت على الترتيب */
static void rumh_sort_checked(int line,Value v){
    for(int i=1;i<v.list->len;i++) (void)value_cmp(v.list->items[i],v.list->items[0],line);
    qsort(v.list->items,v.list->len,sizeof(Value),cmp_values_qsort);
}
static void rumh_list_sort(Env* e,int line,const char* name){
    Value v=env_get(e,name,line); if(v.type!=5)rumh_need_error(line,"«رتب» تحتاج إلى قائمة",v);
    rumh_sort_checked(line,v);
}
static void rumh_list_reverse(Env* e,int line,const char* name){
    Value v=env_get(e,name,line); if(v.type!=5)rumh_need_error(line,"«اعكس» تحتاج إلى قائمة",v);
    for(int i=0,j=v.list->len-1;i<j;i++,j--){ Value t=v.list->items[i];
        v.list->items[i]=v.list->items[j]; v.list->items[j]=t; }
}
static void rumh_list_sort_value(int line,Value v){
    if(v.type!=5)rumh_need_error(line,"«رتب» تحتاج إلى قائمة",v);
    rumh_sort_checked(line,v); }
static void rumh_list_reverse_value(int line,Value v){
    if(v.type!=5)rumh_need_error(line,"«اعكس» تحتاج إلى قائمة",v);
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
    Value v=env_get(e,name,line);
    if(!is_str(v))rumh_need_error(line,"«بحروف كبيرة» تحتاج إلى نص",v);
    char* s=value_to_string(v);
    char* r=str_case(s,1); free(s); return v_str_own(r);
}
static Value rumh_lower(Env* e,int line,const char* name){
    Value v=env_get(e,name,line);
    if(!is_str(v))rumh_need_error(line,"«بحروف صغيرة» تحتاج إلى نص",v);
    char* s=value_to_string(v);
    char* r=str_case(s,0); free(s); return v_str_own(r);
}
static Value rumh_upper_value(Value v,int line){
    if(!is_str(v))rumh_need_error(line,"«بحروف كبيرة» تحتاج إلى نص",v);
    char* s=value_to_string(v);
    char* r=str_case(s,1); free(s); return v_str_own(r); }
static Value rumh_lower_value(Value v,int line){
    if(!is_str(v))rumh_need_error(line,"«بحروف صغيرة» تحتاج إلى نص",v);
    char* s=value_to_string(v);
    char* r=str_case(s,0); free(s); return v_str_own(r); }
static Value rumh_split(int line,Value v,Value sep){
    /* قسّم 1000 على 3 قسمة عددية لا تقسيم نصي صامت،
       وقسّم النص على «-» تقسيم؛ الخلط خطأ عربي واضح */
    if(is_num(v)&&is_num(sep)) return rumh_binop(line,"/",v,sep);
    if(!is_str(v)||!is_str(sep))
        rumh_error(line,"«قسّم ... على ...» تحتاج عددين للقسمة أو نصين للتقسيم.");
    char* s=value_to_string(v); char* sp=value_to_string(sep);
    if(!sp[0])rumh_error(line,"الفاصل لا يمكن أن يكون فارغاً.");
    Value r={0}; r.type=5; r.list=calloc(1,sizeof(List));
    char* cur=s; size_t sl=strlen(sp);
    while(1){ char* hit=strstr(cur,sp);
        if(!hit){ list_push(&r,v_str(cur)); break; }
        size_t n=hit-cur; char* part=malloc(n+1); memcpy(part,cur,n); part[n]=0;
        list_push(&r,v_str_own(part)); cur=hit+sl; }
    free(s);free(sp); return r;
}
static Value rumh_join(int line,Value v,Value sep){
    if(v.type!=5)rumh_need_error(line,"«اجمع» تحتاج إلى قائمة",v);
    if(!is_str(sep))rumh_need_error(line,"الفاصل في «اجمع» يحتاج إلى نص",sep);
    char* sp=value_to_string(sep); size_t cap=256,len=0; char* r=malloc(cap); r[0]=0;
    for(int i=0;i<v.list->len;i++){ char* part=value_to_string(v.list->items[i]);
        size_t need=len+strlen(part)+(i?strlen(sp):0)+1;
        while(need>cap){cap*=2;r=realloc(r,cap);}
        if(i){strcat(r,sp);len+=strlen(sp);} strcat(r,part); len+=strlen(part); free(part); }
    free(sp); return v_str_own(r);
}
static Value rumh_replace(int line,Value v,Value oldv,Value newv){
    if(!is_str(oldv))rumh_need_error(line,"القديم في «استبدل» يحتاج إلى نص",oldv);
    if(!is_str(newv))rumh_need_error(line,"الجديد في «استبدل» يحتاج إلى نص",newv);
    if(!is_str(v))rumh_need_error(line,"النص في «استبدل» يحتاج إلى نص",v);
    char* s=value_to_string(v); char* o=value_to_string(oldv); char* nw=value_to_string(newv);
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
            "النمط «%s» غير صحيح: %s",pat,detail);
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
    if(!is_str(text))rumh_need_error(line,"النص في «طابق» يحتاج إلى نص",text);
    if(!is_str(pat))rumh_need_error(line,"النمط في «طابق» يحتاج إلى نص",pat);
    char* s=value_to_string(text); char* p=value_to_string(pat);
    regex_t re; regex_compile(line,&re,p);
    regmatch_t pm[1]; int found=regex_search_from(&re,s,0,pm,1);
    regfree(&re); free(s); free(p); return v_bool(found); }
static Value rumh_regex_search(int line,Value text,Value pat){
    if(!is_str(text))rumh_need_error(line,"النص في «ابحث» يحتاج إلى نص",text);
    if(!is_str(pat))rumh_need_error(line,"النمط في «ابحث» يحتاج إلى نص",pat);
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
    if(!is_str(text))rumh_need_error(line,"النص في «استبدل بنمط» يحتاج إلى نص",text);
    if(!is_str(pat))rumh_need_error(line,"النمط في «استبدل بنمط» يحتاج إلى نص",pat);
    if(!is_str(repl))rumh_need_error(line,"البديل في «استبدل بنمط» يحتاج إلى نص",repl);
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
    if(!is_str(text))rumh_need_error(line,"النص في «قسّم بنمط» يحتاج إلى نص",text);
    if(!is_str(pat))rumh_need_error(line,"النمط في «قسّم بنمط» يحتاج إلى نص",pat);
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
    /* الكسري كان يُقتطع صامتاً، والمعكوس يُبدَّل صامتاً هنا
       وبرسالة عامة في المفسّر، والمنطقي يمرّ 1 */
    if(lo.type==1||!is_num(lo)||hi.type==1||!is_num(hi)){
        Value bad=(lo.type==1||!is_num(lo))?lo:hi;
        char buf[256]; snprintf(buf,sizeof buf,"حدّا العدد العشوائي يجب أن يكونا عددين، لكن الذي أعطيته %s.",rumh_type_name_ar(bad)); rumh_error(line,buf); }
    if(as_double(lo)!=floor(as_double(lo))||as_double(hi)!=floor(as_double(hi))){
        double bad=as_double(lo)!=floor(as_double(lo))?as_double(lo):as_double(hi);
        char buf[256]; snprintf(buf,sizeof buf,"حدّا العدد العشوائي يجب أن يكونا عددين بلا كسر، لكن الذي أعطيته %g، وفيه كسر.",bad); rumh_error(line,buf); }
    long long a=(long long)as_double(lo),b=(long long)as_double(hi);
    if(b<a){ char buf[256]; snprintf(buf,sizeof buf,"الحد الأدنى للعدد العشوائي أكبر من الحد الأعلى: كتبت من %lld إلى %lld. اكتب الأصغر أولاً.",a,b); rumh_error(line,buf); }
    return v_int(a + (long long)(rand()%(b-a+1)));
}
static Value rumh_choice(int line,Value v){
    if(v.type==5){ if(!v.list->len)rumh_error(line,"القائمة فارغة.");
        return v.list->items[rand()%v.list->len]; }
    if(is_str(v)){ long n=str_cp(v); if(!n)rumh_error(line,"النص فارغ.");
        return v_str_own(utf8_at(str_cstr(v),rand()%(int)n)); }
    rumh_need_error(line,"«اختر» تحتاج إلى قائمة أو نص",v); return v_nil();
}
static Value rumh_sqrt(int line,Value v){
    if(v.type==1||!is_num(v))rumh_need_error(line,"«الجذر التربيعي» يحتاج إلى عدد غير سالب",v); /* type 1 قيمة منطقية، ليست عدداً هنا */
    if(as_double(v)<0){ char buf[512]; snprintf(buf,sizeof buf,"«الجذر التربيعي» يحتاج إلى عدد غير سالب، لكن الذي أعطيته %g، وهو سالب.",as_double(v)); rumh_error(line,buf); }
    return v_double(sqrt(as_double(v)));
}
static Value rumh_today(void){ char buf[32]; time_t t=time(NULL);
    strftime(buf,sizeof buf,"%Y-%m-%d",localtime(&t)); return v_str(buf); }
static Value rumh_now(void){ char buf[32]; time_t t=time(NULL);
    strftime(buf,sizeof buf,"%Y-%m-%d %H:%M:%S",localtime(&t)); return v_str(buf); }
/* «انتظر … ثواني» بغير عدد كان يُتجاهل صامتاً هنا وبرسالة
   مضيف عامة في المفسّر، والقيمة المنطقية تنتظر ثانية،
   والسالب يُتجاهل صامتاً هنا وبرسالة عامة في المفسّر.
   الفحص يسمّي نوع ما أُعطي أو قيمته، مطابقاً للمفسّر. */
static void rumh_sleep(int line,Value v){
    if(v.type==1||!is_num(v)){ /* type 1 قيمة منطقية، ليست عدداً هنا */
        char buf[512];
        snprintf(buf,sizeof buf,
            "مدة الانتظار يجب أن تكون عدداً من الثواني، لكن الذي أعطيته %s.",
            rumh_type_name_ar(v));
        rumh_error(line,buf);
    }
    if(as_double(v)<0){
        char buf[512];
        snprintf(buf,sizeof buf,
            "مدة الانتظار يجب أن تكون عدداً غير سالب من الثواني، لكن الذي أعطيته %g، وهو سالب.",
            as_double(v));
        rumh_error(line,buf);
    }
    if(as_double(v)>0) usleep((useconds_t)(as_double(v)*1000000));
}
static void rumh_save_file(int line,Value v,Value path_v,int append){
    if(!is_str(path_v))rumh_need_error(line,"مسار الملف يحتاج إلى نص",path_v);
    const char* path=str_cstr(path_v);
    FILE* f=fopen(path,append?"a":"w");
    if(!f)rumh_error(line,"تعذّر فتح الملف.");
    char* s=value_to_string(v); fputs(s,f); free(s); fclose(f);
}
static Value rumh_read_file(int line,Value path_v){
    if(!is_str(path_v))rumh_need_error(line,"مسار الملف يحتاج إلى نص",path_v);
    const char* path=str_cstr(path_v);
    /* مجلد يُفتح بنجاح على Linux ثم يقرأ فارغاً بصمت؛ ارفضه صراحة */
    struct stat st;
    if(stat(path,&st)==0&&S_ISDIR(st.st_mode)){
        char msg[1024];
        snprintf(msg,sizeof msg,"«%s» مجلد لا ملف، فلا محتوى نصياً له. أعطني اسم ملف داخل المجلد.",path);
        rumh_error(line,msg);
    }
    FILE* f=fopen(path,"rb");
    if(!f){
        char msg[1024];
        snprintf(msg,sizeof msg,"الملف غير موجود أو لا يُقرأ: «%s». تأكد من الاسم والمسار.",path);
        rumh_error(line,msg);
    }
    size_t cap=4096,len=0; char* buf=malloc(cap); size_t r;
    while((r=fread(buf+len,1,cap-len-1,f))>0){ len+=r;
        if(cap-len<1024){cap*=2;buf=realloc(buf,cap);} }
    int read_failed=ferror(f);
    fclose(f);
    if(read_failed){ free(buf); rumh_error(line,"تعذّرت قراءة الملف كاملاً."); }
    buf[len]=0;
    /* علامة BOM في أول ملف نصي ليست جزءاً من محتواه */
    if(len>=3&&(unsigned char)buf[0]==0xEF&&(unsigned char)buf[1]==0xBB
       &&(unsigned char)buf[2]==0xBF){
        memmove(buf,buf+3,len-2); len-=3;
    }
    return v_str_own(buf);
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
        if(end==buf)rumh_error(line,"الجواب يجب أن يكون عدداً.");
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
    env_capture(env); v.closure=env; v.nparams=nparams; v.is_gen=is_gen;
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
/* عدد الوسائط بصيغة عربية صحيحة: لا شيء/وسيطاً واحداً/وسيطين/
   3-10 وسائط/أكثر من 10 وسيطاً، فلا «1 وسائط» في وجه المبتدئ. */
static void rumh_args_phrase(char* buf,size_t cap,int n){
    if(n==0)snprintf(buf,cap,"لا شيء");
    else if(n==1)snprintf(buf,cap,"وسيطاً واحداً");
    else if(n==2)snprintf(buf,cap,"وسيطين");
    else if(n<=10)snprintf(buf,cap,"%d وسائط",n);
    else snprintf(buf,cap,"%d وسيطاً",n);
}
static void rumh_arg_count_error(int line,const char* name,int want,int got){
    char w[64],g[64],buf[512];
    rumh_args_phrase(w,sizeof w,want);
    rumh_args_phrase(g,sizeof g,got);
    snprintf(buf,sizeof buf,"الدالة «%s» تستقبل %s، وقد أعطيتها %s.",name,w,g);
    rumh_error(line,buf);
}
static Value rumh_call_args(Env* e,int line,const char* name,
                            Value* args,int nargs){
    const char* ikey=intern_cached(name,0);
    if(ikey) for(Env* c=e;c;c=c->parent){ Value fv;
        if(env_lookup_key(c,ikey,&fv)){
            if(fv.type==9){
                if(fv.nparams!=nargs){
                    rumh_arg_count_error(line,name,fv.nparams,nargs);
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
            rumh_arg_count_error(line,name,fn_registry[i].nparams,nargs);
        }
        if(fn_registry[i].is_gen) return rumh_gen_start_fn(
            line,fn_registry[i].fn,
            fn_registry[i].closure?fn_registry[i].closure:e,args,nargs);
        return fn_registry[i].fn(fn_registry[i].closure?fn_registry[i].closure:e,
                                 args,nargs,line);
    }
    char buf[512]; snprintf(buf,sizeof buf,"لا أعرف الدالة «%s».",name);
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
            "المزخرفة «%s» يجب أن ترجع دالة مغلفة.",dec_name);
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
            snprintf(buf,sizeof buf,"الصنف الأب «%s» غير معرّف.",parent);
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
        fn.fn=c->mfns[i]; env_capture(e); fn.closure=e;
        fn.nparams=c->mparams[i]+1; fn.is_gen=c->mgens[i];
        Value wrapped=rumh_call(e,line,dec_name,1,fn);
        if(wrapped.type!=9||wrapped.nparams<1){
            char buf[512]; snprintf(buf,sizeof buf,
                "المزخرفة «%s» يجب أن ترجع دالة مغلفة.",dec_name);
            rumh_error(line,buf); }
        c->mfns[i]=wrapped.fn; c->mparams[i]=wrapped.nparams-1;
        c->mgens[i]=wrapped.is_gen; c->mclosures[i]=wrapped.closure;
        return;
    }
    rumh_error(line,"لم أجد الأسلوب المطلوب للزخرفة.");
}
static void collect_fields(RumhClass* c,Map* m){
    if(c->parent)collect_fields(c->parent,m);
    for(int i=0;i<c->nfields;i++){ Value t; if(!map_get(m,c->fields[i],&t))map_set(m,c->fields[i],v_nil()); }
}
static RUMH_NOINLINE Value v_class(RumhClass* c){ Value v={0}; v.type=8; v.klass=c; return v; }
static void rumh_map_set_field(Map* m,const char* field,Value val);
static Value rumh_new(Env* e,int line,const char* class_name,int n,...){
    RumhClass* c=NULL; Value cv;
    for(Env* cur=e;cur;cur=cur->parent)
        if(env_lookup(cur,class_name,&cv)){ if(cv.type==8)c=cv.klass; break; }
    if(!c)c=find_class(class_name);
    if(!c){ char buf[512]; snprintf(buf,sizeof buf,"لا أعرف الصنف «%s».",class_name);
        rumh_error(line,buf); }
    Value v={0}; v.type=7; v.klass=c; v.map=calloc(1,sizeof(Map));
    collect_fields(c,v.map);
    va_list ap; va_start(ap,n);
    for(int i=0;i<n;i++){ const char* k=va_arg(ap,const char*); Value val=va_arg(ap,Value);
        rumh_map_set_field(v.map,k,val); }
    va_end(ap); return v;
}
/* معلومة بأل أو بلا أل: عمر التلميذ يجد العمر، ولغة الكتاب يجد لغة */
static const char* rumh_field_alias(const char* field){
    static const char* pairs[][2]={
        {"النتيجة","result"},{"نتيجة","result"},
        {"رقم_التحديث","update_id"},
        {"الرسالة","message"},{"رسالة","message"},
        {"النص","text"},{"نص","text"},
        {"المحادثة","chat"},{"محادثة","chat"},
        {"الرقم","id"},{"رقم","id"},
        {"رقم_المحادثة","chat_id"},
        {"الحالة","ok"},{"الوصف","description"}};
    for(size_t i=0;i<sizeof(pairs)/sizeof(pairs[0]);i++)
        if(!strcmp(field,pairs[i][0]))return pairs[i][1];
    return NULL;
}
static int rumh_map_get_field(Map* m,const char* field,Value* out){
    if(map_get(m,field,out))return 1;
    if(!strncmp(field,"ال",4)&&field[4]&&map_get(m,field+4,out))return 1;
    char* alt=malloc(strlen(field)+5);
    strcpy(alt,"ال"); strcat(alt,field);
    int found=map_get(m,alt,out); free(alt);
    if(found)return 1;
    const char* alias=rumh_field_alias(field);
    return alias?map_get(m,alias,out):0;
}
static Value rumh_has_field_env(Env* e,int line,const char* obj,const char* field){
    Value v=env_get(e,obj,line); Value t;
    if(v.type!=6&&v.type!=7)return v_bool(0);
    return v_bool(rumh_map_get_field(v.map,field,&t));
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
/* حذف معلومة بمفتاح ديناميكي، بنفس حلّ أل كما في القراءة/الكتابة */
static int rumh_map_delete_field(Map* m,const char* field){
    const char* cands[3]; int n=0;
    cands[n++]=field;
    char* alt=malloc(strlen(field)+5);
    if(!strncmp(field,"ال",4)&&field[4]) cands[n++]=field+4;
    else { strcpy(alt,"ال"); strcat(alt,field); cands[n++]=alt; }
    int done=0;
    for(int c=0;c<n&&!done;c++){
        const char* key=intern_cached(cands[c],0);
        if(!key)continue;
        for(int i=0;i<m->len;i++) if(m->keys[i]==key){
            memmove(&m->keys[i],&m->keys[i+1],(m->len-i-1)*sizeof(char*));
            memmove(&m->vals[i],&m->vals[i+1],(m->len-i-1)*sizeof(Value));
            m->len--; map_index_invalidate(m); done=1; break; }
    }
    free(alt); return done;
}
static Value rumh_card_keys(int line,Value v){
    if(v.type!=6&&v.type!=7)rumh_need_error(line,"«مفاتيح» تحتاج إلى بطاقة",v);
    Value r=rumh_list(line,0);
    for(int i=0;i<v.map->len;i++)list_push(&r,v_str(v.map->keys[i]));
    return r;
}
/* خطأ معلومة مفقودة: يسمّيها ويذكر الموجود في البطاقة فعلاً
   (أول 8 مفاتيح) حتى يصحح المبتدئ الكتابة بنفسه. */
static void rumh_missing_field_error(int line,Map* m,int is_obj,
                                     const char* field){
    char buf[1024]; int off=0;
    if(m->len==0){
        snprintf(buf,sizeof buf,
            "المعلومة «%s» غير موجودة، و%s بعد. أضف إليها أولاً.",
            field,is_obj?"هذا الشيء فارغ":"البطاقة فارغة");
        rumh_error(line,buf);
    }
    off+=snprintf(buf+off,sizeof buf-off,
        "المعلومة «%s» غير موجودة في %s. الموجود فيها: ",
        field,is_obj?"هذا الشيء":"البطاقة");
    int shown=m->len<8?m->len:8;
    for(int i=0;i<shown&&off<(int)sizeof buf-64;i++)
        off+=snprintf(buf+off,sizeof buf-off,"%s%s",
                      i?"، ":"",m->keys[i]);
    if(m->len>shown&&off<(int)sizeof buf-64)
        off+=snprintf(buf+off,sizeof buf-off,"، وغيرها");
    snprintf(buf+off,sizeof buf-off,".");
    rumh_error(line,buf);
}
static Value rumh_field(Env* e,int line,const char* obj,const char* field){
    Value v=env_get(e,obj,line);
    if(v.type==6||v.type==7){ Value t;
        if(rumh_map_get_field(v.map,field,&t))return t;
        rumh_missing_field_error(line,v.map,v.type==7,field); }
    rumh_need_error(line,"المعلومات تحتاج إلى بطاقة أو شيء من صنف",v); return v_nil();
}
static Value rumh_field_value(int line,Value v,const char* field){
    if(v.type==6||v.type==7){ Value t;
        if(rumh_map_get_field(v.map,field,&t))return t;
        rumh_missing_field_error(line,v.map,v.type==7,field); }
    rumh_need_error(line,"المعلومات تحتاج إلى بطاقة أو شيء من صنف",v); return v_nil(); }
static Value rumh_field_dynamic_value(int line,Value v,Value key){
    char* k=value_to_string(key);
    Value r=rumh_field_value(line,v,k); free(k); return r; }
static void rumh_set_field_value(int line,Value v,const char* field,Value val){
    if(v.type==6||v.type==7){ rumh_map_set_field(v.map,field,val); return; }
    rumh_need_error(line,"المعلومات تحتاج إلى بطاقة أو شيء من صنف",v); }
static Value rumh_field_dynamic(Env* e,int line,const char* obj,Value key){
    char* k=value_to_string(key);
    Value r=rumh_field(e,line,obj,k); free(k); return r;
}
static void rumh_set_field(Env* e,int line,const char* obj,const char* field,Value val){
    Value v=env_get(e,obj,line);
    if(v.type==6||v.type==7){ rumh_map_set_field(v.map,field,val); return; }
    rumh_need_error(line,"المعلومات تحتاج إلى بطاقة أو شيء من صنف",v);
}
static void rumh_set_dynamic_value(int line,Value v,Value key,Value val){
    char* k=value_to_string(key);
    if(v.type==6||v.type==7){ rumh_map_set_field(v.map,k,val); free(k); return; }
    free(k); rumh_need_error(line,"المعلومات تحتاج إلى بطاقة أو شيء من صنف",v); }
static void rumh_set_dynamic(Env* e,int line,const char* obj,Value key,Value val){
    rumh_set_dynamic_value(line,env_get(e,obj,line),key,val); }
static Value rumh_method_value(Env* e,int line,Value self,
                               const char* method,int nargs,...){
    Value args[64]; va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs&&i<64;i++)args[i]=va_arg(ap,Value);
    va_end(ap);
    if(self.type==6){ Value fv;
        if(map_get(self.map,method,&fv)&&fv.type==9){
            if(fv.nparams!=nargs)rumh_arg_count_error(line,method,fv.nparams,nargs);
            if(fv.is_gen) return rumh_gen_start_fn(
                line,fv.fn,fv.closure?fv.closure:e,args,nargs);
            return fv.fn(fv.closure?fv.closure:e,args,nargs,line);
        }
        char buf[512]; snprintf(buf,sizeof buf,"غير موجودة دالة «%s» هنا.",method);
        rumh_error(line,buf);
    }
    if(self.type!=7)rumh_error(line,"النداء يجب أن يكون على شيء من صنف.");
    for(RumhClass* c=self.klass;c;c=c->parent)
        for(int i=0;i<c->nmethods;i++) if(!strcmp(c->mnames[i],method)){
            if(c->mparams[i]!=nargs){
                rumh_arg_count_error(line,method,c->mparams[i],nargs);
            }
            Value full[65]; full[0]=self;
            for(int j=0;j<nargs;j++)full[j+1]=args[j];
            if(c->mgens[i]) return rumh_gen_start_fn(
                line,c->mfns[i],c->mclosures[i]?c->mclosures[i]:e,
                full,nargs+1);
            return c->mfns[i](c->mclosures[i]?c->mclosures[i]:e,
                              full,nargs+1,line);
        }
    char buf[512]; snprintf(buf,sizeof buf,"الصنف ليست له دالة «%s».",method);
    rumh_error(line,buf); return v_nil(); }
static Value rumh_method(Env* e,int line,const char* obj,const char* method,int nargs,...){
    Value self=env_get(e,obj,line);
    Value args[64]; va_list ap; va_start(ap,nargs);
    for(int i=0;i<nargs&&i<64;i++)args[i]=va_arg(ap,Value);
    va_end(ap);
    /* تفويض بلا إعادة تمرير varargs: نفس منطق القيمة عبر مصفوفة */
    if(self.type==6){ Value fv;
        if(map_get(self.map,method,&fv)&&fv.type==9){
            if(fv.nparams!=nargs)rumh_arg_count_error(line,method,fv.nparams,nargs);
            if(fv.is_gen) return rumh_gen_start_fn(
                line,fv.fn,fv.closure?fv.closure:e,args,nargs);
            return fv.fn(fv.closure?fv.closure:e,args,nargs,line);
        }
        char buf[512]; snprintf(buf,sizeof buf,"غير موجودة دالة «%s» هنا.",method);
        rumh_error(line,buf);
    }
    if(self.type!=7)rumh_error(line,"النداء يجب أن يكون على شيء من صنف.");
    for(RumhClass* c=self.klass;c;c=c->parent)
        for(int i=0;i<c->nmethods;i++) if(!strcmp(c->mnames[i],method)){
            if(c->mparams[i]!=nargs){
                rumh_arg_count_error(line,method,c->mparams[i],nargs);
            }
            Value full[65]; full[0]=self;
            for(int j=0;j<nargs;j++)full[j+1]=args[j];
            if(c->mgens[i]) return rumh_gen_start_fn(
                line,c->mfns[i],c->mclosures[i]?c->mclosures[i]:e,
                full,nargs+1);
            return c->mfns[i](c->mclosures[i]?c->mclosures[i]:e,
                              full,nargs+1,line);
        }
    char buf[512]; snprintf(buf,sizeof buf,"الصنف ليست له دالة «%s».",method);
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
    if(*j->p!='"') rumh_error(j->line,"JSON غير صحيح: كنت أنتظر نصاً.");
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
    if(*j->p!='"') rumh_error(j->line,"JSON غير صحيح: نص لم يُغلق.");
    j->p++; out[len]=0; return out;
}
static Value json_value(JsonParser* j){
    json_ws(j);
    if(*j->p=='{'){ j->p++; Value v={0}; v.type=6; v.map=calloc(1,sizeof(Map));
        json_ws(j);
        if(*j->p=='}'){j->p++;return v;}
        while(1){ json_ws(j); char* k=json_string(j); json_ws(j);
            if(*j->p!=':') rumh_error(j->line,"JSON غير صحيح: كنت أنتظر «:».");
            j->p++; Value val=json_value(j); map_set(v.map,k,val); free(k);
            json_ws(j);
            if(*j->p==','){j->p++;continue;}
            if(*j->p=='}'){j->p++;break;}
            rumh_error(j->line,"JSON غير صحيح."); }
        return v; }
    if(*j->p=='['){ j->p++; Value v={0}; v.type=5; v.list=calloc(1,sizeof(List));
        json_ws(j);
        if(*j->p==']'){j->p++;return v;}
        while(1){ list_push(&v,json_value(j)); json_ws(j);
            if(*j->p==','){j->p++;continue;}
            if(*j->p==']'){j->p++;break;}
            rumh_error(j->line,"JSON غير صحيح."); }
        return v; }
    if(*j->p=='"') return v_str_own(json_string(j));
    if(!strncmp(j->p,"true",4)){j->p+=4;return v_bool(1);}
    if(!strncmp(j->p,"false",5)){j->p+=5;return v_bool(0);}
    if(!strncmp(j->p,"null",4)){j->p+=4;return v_nil();}
    char* end; double d=strtod(j->p,&end);
    if(end==j->p) rumh_error(j->line,"JSON غير صحيح.");
    j->p=end;
    return d==floor(d)&&fabs(d)<9e15?v_int((long long)d):v_double(d);
}
static Value rumh_json_parse(int line,Value v){
    char* s=value_to_string(v);
    JsonParser j={s,line};
    Value r=json_value(&j);
    json_ws(&j);
    if(*j.p) rumh_error(line,"JSON غير صحيح: زوائد بعد القيمة.");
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
#ifdef _WIN32
    /* لا fork على Windows ومكتبة التشغيل ليست آمنة للخيوط
       المتوازية، فتُحفظ المهمة وتُنفَّذ عند طلب نتيجتها:
       النتيجة نفسها، بلا توازٍ حقيقي (حد موثق). */
    Task* t=calloc(1,sizeof(Task));
    t->deferred=1; t->env=e; t->name=xstrdup(name);
    t->nargs=nargs<64?nargs:64; t->line=line; t->fd=-1;
    for(int i=0;i<t->nargs;i++) t->args[i]=args[i];
    Value v={0}; v.type=12; v.task=t; return v;
#else
    int fds[2];
    if(pipe(fds)!=0) rumh_error(line,"لم أستطع بدء المهمة.");
    fflush(stdout); fflush(stderr);
    pid_t pid=fork();
    if(pid<0){ close(fds[0]); close(fds[1]);
        rumh_error(line,"لم أستطع بدء المهمة."); }
    if(pid==0){ /* الابن: ينفذ ويرسل النتيجة ثم يخرج */
        close(fds[0]);
        try_depth=0; /* لا ترث محاولات الأب */
        jmp_buf jb; try_push(&jb);
        if(setjmp(jb)==0){
            Value r=rumh_call_args(e,line,name,args,nargs);
            try_pop();
            if(!task_serializable(r)){
                const char* m="Eنتيجة المهمة يجب أن تكون عدداً أو نصاً أو قائمة أو بطاقة، لا شيء من صنف أو دالة.";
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
#endif
}
static Value rumh_task_result(int line,Value v){
    if(v.type!=12) rumh_error(line,"نتيجة مهمة تحتاج إلى مهمة بدأت بـ«ابدأ مهمة».");
    Task* t=v.task;
    if(t->has_result) return t->result;
    if(t->err) rumh_error(line,t->err);
#ifdef _WIN32
    if(t->deferred){
        t->deferred=0; t->done=1;
        /* عزل تقريبي كـfork: لقطة روابط البيئة العامة تُستعاد
           بعد المهمة فلا تتسرب تعديلات المتغيرات العامة.
           تعديل قائمة/بطاقة مشتركة نفسها قد يتسرب (حد موثق). */
        Env* ge=global_env;
        int saved_nvars=ge->nvars;
        char* saved_ikeys[ENV_INLINE]; Value saved_ivals[ENV_INLINE];
        for(int i=0;i<ENV_INLINE;i++){
            saved_ikeys[i]=ge->ikeys[i]; saved_ivals[i]=ge->ivals[i];
        }
        int saved_olen=ge->overflow?ge->overflow->len:0;
        char** saved_okeys=NULL; Value* saved_ovals=NULL;
        if(ge->overflow&&saved_olen>0){
            saved_okeys=malloc((size_t)saved_olen*sizeof(char*));
            saved_ovals=malloc((size_t)saved_olen*sizeof(Value));
            for(int i=0;i<saved_olen;i++){
                saved_okeys[i]=ge->overflow->keys[i];
                saved_ovals[i]=ge->overflow->vals[i];
            }
        }
        Value r=v_nil(); int task_failed=0;
        char task_err[1200]; int task_err_line=t->line;
        jmp_buf jb; try_push(&jb);
        if(setjmp(jb)==0){
            r=rumh_call_args(t->env,t->line,t->name,t->args,t->nargs);
            try_pop();
        } else {
            task_failed=1;
            snprintf(task_err,sizeof task_err,
                     "المهمة وقع فيها خطأ: %s (في السطر %d)",
                     rumh_last_error,rumh_last_error_line);
            task_err_line=line;
        }
        ge->nvars=saved_nvars;
        for(int i=0;i<ENV_INLINE;i++){
            ge->ikeys[i]=saved_ikeys[i]; ge->ivals[i]=saved_ivals[i];
        }
        if(ge->overflow){
            ge->overflow->len=saved_olen;
            for(int i=0;i<saved_olen;i++){
                ge->overflow->keys[i]=saved_okeys[i];
                ge->overflow->vals[i]=saved_ovals[i];
            }
            map_index_invalidate(ge->overflow);
        }
        free(saved_okeys); free(saved_ovals);
        if(task_failed) rumh_error(task_err_line,task_err);
        if(!task_serializable(r))
            rumh_error(line,"نتيجة المهمة يجب أن تكون عدداً أو نصاً أو قائمة أو بطاقة، لا شيء من صنف أو دالة.");
        /* نفس تمرير JSON كما عملية fork حتى تتطابق النتائج */
        Value parsed=rumh_json_parse(line,
            v_str(value_to_string(rumh_to_json(r))));
        t->result=parsed; t->has_result=1;
        return parsed;
    }
#endif
    size_t cap=4096,len=0; char* buf=malloc(cap); ssize_t r;
    while((r=read(t->fd,buf+len,cap-len-1))>0){ len+=r;
        if(cap-len<1024){ cap*=2; buf=realloc(buf,cap); } }
#ifdef _WIN32
    rumh_error(line,"المهمة انتهت بلا نتيجة.");
    return v_nil();
#else
    buf[len]=0; close(t->fd);
    int status=0; while(waitpid(t->pid,&status,0)<0&&errno==EINTR){}
    t->done=1;
    if(len==0||buf[0]=='E'){
        char msg[1400];
        if(len>1) snprintf(msg,sizeof msg,"المهمة وقع فيها خطأ: %s",buf+1);
        else snprintf(msg,sizeof msg,
            "المهمة انتهت بلا نتيجة (رمز الخروج %d).",
            WIFEXITED(status)?WEXITSTATUS(status):-1);
        t->err=xstrdup(msg); free(buf);
        rumh_error(line,t->err);
    }
    Value parsed=rumh_json_parse(line,v_str(buf+1));
    free(buf);
    t->result=parsed; t->has_result=1;
    return parsed;
#endif
}
/* ===== مولدات كسولة: عملية فرعية تتوقف عند كل «أعط» =====
   البروتوكول: الأب يكتب N لطلب قيمة أو Q للإغلاق؛ الابن يرد
   «O <طول>\n<JSON>» أو «D\n» عند النهاية أو «E <طول>\n<رسالة>».
   الابن ينتظر أول N قبل تنفيذ الجسم (كسول فعلاً)، و«أعط» ترسل
   القيمة وتنتظر الطلب التالي. تعديلات المولد لا ترجع للأب. */
static _Thread_local int gen_rfd=-1, gen_wfd=-1; /* في الابن/الخيط فقط */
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
        rumh_error(line,"«أعط» تعمل فقط داخل دالة مولدة.");
    if(!task_serializable(v))
        rumh_error(line,"قيمة «أعط» يجب أن تكون عدداً أو نصاً أو قائمة أو بطاقة، لا شيء من صنف أو دالة أو مولد.");
    char* j=value_to_string(rumh_to_json(v));
    fflush(stdout); fflush(stderr);
    gen_send(gen_wfd,'O',j); free(j);
    char req=0;
    if(!gen_read_all(gen_rfd,&req,1)||req=='Q'){
#ifdef _WIN32
        pthread_exit(NULL);
#else
        _exit(0);
#endif
    }
}
#ifdef _WIN32
/* مولد Windows: خيط بنفس بروتوكول الأنابيب؛ الأب محجوب أثناء
   عمل المولد والمولد محجوب عند «أعط»، فلا وصول متزامن لمكتبة
   التشغيل. حالة try لكل خيط (thread-local أعلاه). */
typedef struct { RumhFn fn; Env* closure; Value* args; int nargs;
                 int line; int rfd; int wfd; } RumhGenThread;
static void* rumh_gen_thread(void* p){
    RumhGenThread* gt=(RumhGenThread*)p;
    gen_rfd=gt->rfd; gen_wfd=gt->wfd;
    char req=0;
    if(gen_read_all(gen_rfd,&req,1)&&req!='Q'){
        try_depth=0;
        jmp_buf jb; try_push(&jb);
        if(setjmp(jb)==0){
            (void)gt->fn(gt->closure,gt->args,gt->nargs,gt->line);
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
    }
    close(gt->rfd); close(gt->wfd);
    free(gt->args); free(gt);
    return NULL;
}
#endif
static Value rumh_gen_start_fn(int line,RumhFn fn,Env* closure,
                               Value* args,int nargs){
#ifdef _WIN32
    int down[2],up[2];
    if(_pipe(down,65536,_O_BINARY)!=0||_pipe(up,65536,_O_BINARY)!=0)
        rumh_error(line,"لم أستطع بدء المولد.");
    fflush(stdout); fflush(stderr);
    RumhGenThread* gt=calloc(1,sizeof(RumhGenThread));
    gt->fn=fn; gt->closure=closure; gt->nargs=nargs; gt->line=line;
    gt->args=calloc((size_t)(nargs>0?nargs:1),sizeof(Value));
    for(int i=0;i<nargs;i++) gt->args[i]=args[i];
    gt->rfd=down[0]; gt->wfd=up[1];
    Gen* g=calloc(1,sizeof(Gen));
    g->rfd=up[0]; g->wfd=down[1]; g->threaded=1;
    if(pthread_create(&g->th,NULL,rumh_gen_thread,gt)!=0){
        close(down[0]);close(down[1]);close(up[0]);close(up[1]);
        rumh_error(line,"لم أستطع بدء المولد.");
    }
    Value v={0}; v.type=13; v.gen=g; return v;
#else
    int down[2],up[2];
    if(pipe(down)!=0||pipe(up)!=0)
        rumh_error(line,"لم أستطع بدء المولد.");
    fflush(stdout); fflush(stderr);
    pid_t pid=fork();
    if(pid<0){ close(down[0]);close(down[1]);close(up[0]);close(up[1]);
        rumh_error(line,"لم أستطع بدء المولد."); }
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
#endif
}
static void rumh_gen_close(Value v){
    if(v.type!=13||v.gen->done) return;
    Gen* g=v.gen; g->done=1;
    (void)gen_write_all(g->wfd,"Q",1);
    close(g->wfd); close(g->rfd);
#ifdef _WIN32
    if(g->threaded) pthread_join(g->th,NULL);
#else
    int status=0; while(waitpid(g->pid,&status,0)<0&&errno==EINTR){}
#endif
}
static int rumh_gen_next(int line,Value v,Value* out){
    if(v.type!=13)
        rumh_error(line,"«التالي» و«لكل» على مولد يحتاجان إلى مولد من دالة مولدة.");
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
    #ifdef _WIN32
    if(g->threaded) pthread_join(g->th,NULL);
#else
    int status=0; while(waitpid(g->pid,&status,0)<0&&errno==EINTR){}
#endif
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
    #ifdef _WIN32
    if(g->threaded) pthread_join(g->th,NULL);
#else
    int status=0; while(waitpid(g->pid,&status,0)<0&&errno==EINTR){}
#endif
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
        free(s); rumh_error(line,"التاريخ يجب أن يكون مثل 2026-12-19."); }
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
        free(s); rumh_error(line,"التاريخ يجب أن يكون مثل 2026-12-19 أو 2026-12-19 13:05:09."); }
    free(s);
    out->tm_year=y-1900; out->tm_mon=mo-1; out->tm_mday=d;
    out->tm_hour=h; out->tm_min=mi; out->tm_sec=se; out->tm_isdst=-1;
    if(has_time)*has_time=(n>=6);
    /* تطبيع/تحقق: mktime يصحح الأيام الفائضة، فنقارن رجوعاً */
    struct tm chk=*out; if(mktime(&chk)==(time_t)-1||
       chk.tm_year!=out->tm_year||chk.tm_mon!=out->tm_mon||
       chk.tm_mday!=out->tm_mday)
        rumh_error(line,"هذا التاريخ غير موجود في التقويم.");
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
    if(!r)rumh_error(line,"نمط تنسيق التاريخ غير صحيح أو طويل جداً.");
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
    if(v.type!=5)rumh_error(line,"نص_جدول يحتاج إلى قائمة بطاقات.");
    size_t cap=256,len=0; char* buf=malloc(cap); buf[0]=0;
    if(v.list->len==0){ free(buf); return v_str(""); }
    Value first=v.list->items[0];
    if(first.type!=6)rumh_error(line,"نص_جدول يحتاج إلى قائمة بطاقات.");
    /* الترويسات: مفاتيح أول بطاقة بترتيبها، ثم مفاتيح جديدة لاحقة */
    Value headers=rumh_list(line,0);
    for(int i=0;i<v.list->len;i++){
        Value card=v.list->items[i];
        if(card.type!=6)rumh_error(line,"نص_جدول يحتاج إلى قائمة بطاقات.");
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
static void rumh_sock_timeout(int fd){ rumh_set_sock_timeout(fd,10); }
static Value rumh_sock_connect(int line,Value host_v,Value port_v){
    char* host=value_to_string(host_v);
    char port[16]; snprintf(port,sizeof port,"%lld",(long long)as_double(port_v));
    struct addrinfo hints={0},*res=NULL,*ai;
    hints.ai_socktype=SOCK_STREAM; hints.ai_family=AF_UNSPEC;
    if(getaddrinfo(host,port,&hints,&res)!=0){
        char msg[512]; snprintf(msg,sizeof msg,
            "تعذّر العثور على المضيف «%s».",host); free(host);
        rumh_error(line,msg); }
    int fd=-1;
    for(ai=res;ai;ai=ai->ai_next){
        fd=socket(ai->ai_family,ai->ai_socktype,ai->ai_protocol);
        if(fd<0)continue;
        rumh_sock_timeout(fd);
        if(connect(fd,ai->ai_addr,ai->ai_addrlen)==0)break;
        rumh_sock_close_fd(fd); fd=-1;
    }
    freeaddrinfo(res); free(host);
    if(fd<0)rumh_error(line,"لم أستطع فتح الاتصال. هل الخادم يعمل والمنفذ صحيح؟");
    return v_int(fd);
}
static Value rumh_sock_listen(int line,Value port_v){
    int port=(int)as_double(port_v);
    int fd=socket(AF_INET,SOCK_STREAM,0);
    if(fd<0)rumh_error(line,"تعذّر إنشاء مقبس الخادم.");
    int yes=1; setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,(const char*)&yes,sizeof yes);
    struct sockaddr_in addr={0};
    addr.sin_family=AF_INET; addr.sin_addr.s_addr=htonl(INADDR_ANY);
    addr.sin_port=htons((unsigned short)port);
    if(bind(fd,(struct sockaddr*)&addr,sizeof addr)!=0||listen(fd,16)!=0){
        rumh_sock_close_fd(fd);
        rumh_error(line,"لم أستطع الاستماع على هذا المنفذ. ربما هو مستعمل."); }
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
#ifdef _WIN32
        if(WSAGetLastError()==WSAETIMEDOUT||WSAGetLastError()==WSAEWOULDBLOCK)
#else
        if(errno==EAGAIN||errno==EWOULDBLOCK)
#endif
            rumh_error(line,"انتهى وقت انتظار المقبس (10 ثوانٍ) بلا معطيات.");
        rumh_error(line,"فشل استقبال المعطيات من المقبس."); }
    buf[r]=0;
    return v_str_own(buf); /* فارغ عند إغلاق الطرف الآخر */
}
static Value rumh_sock_close(Value sock){
    if(sock.type==2&&sock.i>=0)rumh_sock_close_fd((int)sock.i);
    return v_nil();
}

/* --- مكتبة المقابس الحية: عميل WebSocket (ws:// وwss://) ---
   مصافحة HTTP مع تحقق Sec-WebSocket-Accept (SHA-1 + base64
   بتنفيذ خاص)، إطارات نصية مقنّعة كما يفرض البروتوكول على
   الزبون، تجميع الشظايا، رد ping بـpong، وإغلاق نظيف.
   wss:// عبر OpenSSL تُفتح بـdlopen إن وُجدت (libssl.so.3):
   تحقق الشهادة والمضيف افتراضياً، وبطاقة خيارات فيها
   «التحقق» خطأ تعطّله (لشهادة ذاتية محلية فقط). */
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
typedef struct { int fd; unsigned char* buf; size_t len,cap,pos;
                 void* ssl; void* ssl_ctx; } WsConn;
/* OpenSSL بـdlopen: لا ربط وقت البناء، وغيابها خطأ عربي عند wss
   وعند الخادم الآمن (HTTPS) */
static void* ssl_lib; static int ssl_tried;
static const void* (*p_TLS_client_method)(void);
static const void* (*p_TLS_server_method)(void);
static void* (*p_SSL_CTX_new)(const void*);
static void (*p_SSL_CTX_set_verify)(void*,int,void*);
static int (*p_SSL_CTX_set_default_verify_paths)(void*);
static long (*p_SSL_CTX_ctrl)(void*,int,long,void*);
static int (*p_SSL_CTX_use_certificate_chain_file)(void*,const char*);
static int (*p_SSL_CTX_use_PrivateKey_file)(void*,const char*,int);
static int (*p_SSL_CTX_check_private_key)(void*);
static void* (*p_SSL_new)(void*);
static int (*p_SSL_set_fd)(void*,int);
static long (*p_SSL_ctrl)(void*,int,long,void*);
static int (*p_SSL_set1_host)(void*,const char*);
static int (*p_SSL_connect)(void*);
static int (*p_SSL_accept)(void*);
static int (*p_SSL_read)(void*,void*,int);
static int (*p_SSL_write)(void*,const void*,int);
static int (*p_SSL_shutdown)(void*);
static void (*p_SSL_free)(void*);
static void (*p_SSL_CTX_free)(void*);
static int ssl_load(void){
    if(ssl_tried) return ssl_lib!=NULL;
    ssl_tried=1;
    if(is_static_executable()) return 0;
    ssl_lib=dlopen("libssl.so.3",RTLD_NOW);
    if(!ssl_lib) ssl_lib=dlopen("libssl.so",RTLD_NOW);
    if(!ssl_lib) return 0;
    p_TLS_client_method=dlsym(ssl_lib,"TLS_client_method");
    p_TLS_server_method=dlsym(ssl_lib,"TLS_server_method");
    p_SSL_CTX_new=dlsym(ssl_lib,"SSL_CTX_new");
    p_SSL_CTX_set_verify=dlsym(ssl_lib,"SSL_CTX_set_verify");
    p_SSL_CTX_set_default_verify_paths=
        dlsym(ssl_lib,"SSL_CTX_set_default_verify_paths");
    p_SSL_CTX_ctrl=dlsym(ssl_lib,"SSL_CTX_ctrl");
    p_SSL_CTX_use_certificate_chain_file=
        dlsym(ssl_lib,"SSL_CTX_use_certificate_chain_file");
    p_SSL_CTX_use_PrivateKey_file=
        dlsym(ssl_lib,"SSL_CTX_use_PrivateKey_file");
    p_SSL_CTX_check_private_key=
        dlsym(ssl_lib,"SSL_CTX_check_private_key");
    p_SSL_new=dlsym(ssl_lib,"SSL_new");
    p_SSL_set_fd=dlsym(ssl_lib,"SSL_set_fd");
    p_SSL_ctrl=dlsym(ssl_lib,"SSL_ctrl");
    p_SSL_set1_host=dlsym(ssl_lib,"SSL_set1_host");
    p_SSL_connect=dlsym(ssl_lib,"SSL_connect");
    p_SSL_accept=dlsym(ssl_lib,"SSL_accept");
    p_SSL_read=dlsym(ssl_lib,"SSL_read");
    p_SSL_write=dlsym(ssl_lib,"SSL_write");
    p_SSL_shutdown=dlsym(ssl_lib,"SSL_shutdown");
    p_SSL_free=dlsym(ssl_lib,"SSL_free");
    p_SSL_CTX_free=dlsym(ssl_lib,"SSL_CTX_free");
    if(!p_TLS_client_method||!p_SSL_CTX_new||!p_SSL_new||!p_SSL_set_fd
       ||!p_SSL_connect||!p_SSL_read||!p_SSL_write||!p_SSL_free){
        ssl_lib=NULL; return 0; }
    return 1;
}
#define WS_MAX 64
static WsConn ws_conns[WS_MAX];
static WsConn* ws_find(int line,Value v){
    int fd=(int)v.i;
    for(int i=0;i<WS_MAX;i++)
        if(ws_conns[i].fd==fd&&fd>0)return &ws_conns[i];
    rumh_error(line,"اتصال المقبس الحي هذا غير مفتوح أو أُغلق.");
    return NULL;
}
static int ws_fill(WsConn* c){
    if(c->pos>0){ memmove(c->buf,c->buf+c->pos,c->len-c->pos);
        c->len-=c->pos; c->pos=0; }
    if(c->len+4096>c->cap){
        c->cap=(c->len+4096)*2;
        c->buf=realloc(c->buf,c->cap);
    }
    ssize_t r=c->ssl?p_SSL_read(c->ssl,c->buf+c->len,
                                (int)(c->cap-c->len))
                     :recv(c->fd,c->buf+c->len,c->cap-c->len,0);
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
static void ws_send_all_conn(int line,WsConn* c,const void* data,size_t n){
    const char* p=data; size_t sent=0;
    while(sent<n){
        ssize_t r=(c&&c->ssl)?p_SSL_write(c->ssl,p+sent,(int)(n-sent))
                              :send(c?c->fd:-1,p+sent,n-sent,0);
        if(r<=0)rumh_error(line,"فشل إرسال المعطيات في المقبس الحي.");
        sent+=(size_t)r;
    }
}
static WsConn* ws_by_fd(int fd){
    for(int i=0;i<WS_MAX;i++)
        if(ws_conns[i].fd==fd&&fd>0)return &ws_conns[i];
    return NULL;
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
    ws_send_all_conn(line,ws_by_fd(fd),head,(size_t)hn);
    if(len){
        unsigned char* masked=malloc(len);
        for(size_t i=0;i<len;i++)masked[i]=payload[i]^mask[i%4];
        ws_send_all_conn(line,ws_by_fd(fd),masked,len);
        free(masked);
    }
}
static int url_bad(const char* u){
    for(size_t i=0;u[i];i++) if((unsigned char)u[i]<=32||u[i]==127) return 1;
    return 0; }
static Value rumh_ws_connect_opts(int line,Value url_v,Value options){
    char* url=value_to_string(url_v);
    if(url_bad(url)){ free(url);
        rumh_error(line,"الرابط فيه مسافة أو سطر جديد. رمّزه قبل الاتصال."); }
    int tls=!strncmp(url,"wss://",6);
    int verify=1;
    if(options.type==6){ Value v;
        if(rumh_map_get_field(options.map,"التحقق",&v))verify=truthy(v); }
    if(!tls&&strncmp(url,"ws://",5)){ free(url);
        rumh_error(line,"رابط المقبس الحي يجب أن يبدأ بـws:// أو wss:// مثل "
                        "ws://127.0.0.1:9000/مسار."); }
    char* rest=url+(tls?6:5);
    char* slash=strchr(rest,'/');
    char* path=xstrdup(slash?slash:"/");
    char* authority=xstrdup(rest);
    if(slash)authority[slash-rest]=0;
    char host[512]; int port=tls?443:80;
    if(authority[0]=='['){
        char* closeb=strchr(authority,']');
        if(!closeb||(size_t)(closeb-authority-1)>=sizeof host){
            free(url); free(path); free(authority);
            rumh_error(line,"رابط المقبس الحي غير صحيح."); }
        memcpy(host,authority+1,(size_t)(closeb-authority-1));
        host[closeb-authority-1]=0;
        if(closeb[1]==':')port=atoi(closeb+2);
    } else {
        char* colon=strrchr(authority,':');
        if(colon){ *colon=0; port=atoi(colon+1); }
        snprintf(host,sizeof host,"%s",authority);
    }
    if(!host[0]||port<1||port>65535){ free(url); free(path); free(authority);
        rumh_error(line,"رابط المقبس الحي غير صحيح: يجب وجود مضيف ومنفذ."); }
    Value fd_v=rumh_sock_connect(line,v_str(host),v_int(port));
    int fd=(int)fd_v.i;
    WsConn* conn=NULL;
    for(int i=0;i<WS_MAX;i++)if(!ws_conns[i].fd){ conn=&ws_conns[i]; break; }
    if(!conn){ rumh_sock_close_fd(fd); free(url); free(path); free(authority);
        rumh_error(line,"فتحت مقابس حية كثيرة جداً (الحد 64)."); }
    conn->fd=fd; conn->buf=NULL; conn->len=conn->cap=conn->pos=0;
    conn->ssl=NULL; conn->ssl_ctx=NULL;
    if(tls){
        if(!ssl_load()){ rumh_sock_close_fd(fd); conn->fd=0;
            free(url); free(path); free(authority);
            rumh_error(line,"المقابس الحية المشفرة wss:// تحتاج إلى "
                            "مكتبة OpenSSL (libssl) ولم توجد."); }
        void* ctx=p_SSL_CTX_new(p_TLS_client_method());
        if(!ctx){ rumh_sock_close_fd(fd); conn->fd=0;
            free(url); free(path); free(authority);
            rumh_error(line,"فشل إنشاء سياق TLS للمقبس الحي."); }
        if(verify){
            if(p_SSL_CTX_set_verify)p_SSL_CTX_set_verify(ctx,1,NULL);
            if(p_SSL_CTX_set_default_verify_paths)
                p_SSL_CTX_set_default_verify_paths(ctx);
        }
        void* ssl=p_SSL_new(ctx);
        if(!ssl||!p_SSL_set_fd(ssl,fd)){
            if(ssl)p_SSL_free(ssl);
            if(p_SSL_CTX_free)p_SSL_CTX_free(ctx);
            rumh_sock_close_fd(fd); conn->fd=0; free(url); free(path); free(authority);
            rumh_error(line,"فشل إنشاء اتصال TLS للمقبس الحي."); }
        if(p_SSL_ctrl)p_SSL_ctrl(ssl,55,0,host); /* SNI */
        if(verify&&p_SSL_set1_host)p_SSL_set1_host(ssl,host);
        if(p_SSL_connect(ssl)!=1){
            p_SSL_free(ssl);
            if(p_SSL_CTX_free)p_SSL_CTX_free(ctx);
            rumh_sock_close_fd(fd); conn->fd=0; free(url); free(path); free(authority);
            rumh_error(line,verify
                ?"فشلت مصافحة TLS أو تحقق الشهادة: تأكد من "
                 "الخادم، أو عطّل «التحقق» لشهادة ذاتية محلية."
                :"فشلت مصافحة TLS مع خادم المقبس الحي."); }
        conn->ssl=ssl; conn->ssl_ctx=ctx;
    }
    unsigned char nonce[16]; rumh_random_bytes(nonce,16);
    char* key=rumh_b64(nonce,16);
    char req[4096];
    int rn=snprintf(req,sizeof req,
        "GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n"
        "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n",path,host,port,key);
    free(url); free(path); free(authority);
    if(rn<0||rn>=(int)sizeof req){ rumh_sock_close_fd(fd); free(key);
        rumh_error(line,"رابط المقبس الحي طويل جداً."); }
    ws_send_all_conn(line,conn,req,(size_t)rn);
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
    if(!ok){ if(conn->ssl){p_SSL_free(conn->ssl);conn->ssl=NULL;}
        if(conn->ssl_ctx&&p_SSL_CTX_free)p_SSL_CTX_free(conn->ssl_ctx);
        conn->ssl_ctx=NULL;
        rumh_sock_close_fd(fd); free(conn->buf); conn->fd=0; conn->buf=NULL;
        conn->len=conn->cap=conn->pos=0;
        rumh_error(line,"المصافحة مع خادم المقبس الحي فشلت: "
                        "تأكد أنه خادم WebSocket."); }
    return v_int(fd);
}
static Value rumh_ws_connect(int line,Value url_v){
    return rumh_ws_connect_opts(line,url_v,v_nil());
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
            rumh_error(line,"رسالة المقبس الحي كبيرة جداً (الحد 16MB)."); }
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
        if(ws_conns[i].ssl){
            if(p_SSL_shutdown)p_SSL_shutdown(ws_conns[i].ssl);
            p_SSL_free(ws_conns[i].ssl); ws_conns[i].ssl=NULL; }
        if(ws_conns[i].ssl_ctx&&p_SSL_CTX_free)
            p_SSL_CTX_free(ws_conns[i].ssl_ctx);
        ws_conns[i].ssl_ctx=NULL;
        rumh_sock_close_fd(fd); free(ws_conns[i].buf);
        ws_conns[i].fd=0; ws_conns[i].buf=NULL;
        ws_conns[i].len=ws_conns[i].cap=ws_conns[i].pos=0;
        return v_nil();
    }
    if(sock.type==2&&fd>=0)rumh_sock_close_fd(fd);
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
    if(x->p==start)rumh_error(x->line,"XML غير صحيح: يُنتظر اسم وسم.");
    size_t n=(size_t)(x->p-start);
    char* name=malloc(n+1); memcpy(name,start,n); name[n]=0;
    return name;
}
static void xml_skip_misc(XmlP* x){
    for(;;){
        xml_skip_ws(x);
        if(!strncmp(x->p,"<?",2)){
            const char* end=strstr(x->p,"?>");
            if(!end)rumh_error(x->line,"XML غير صحيح: إعلان لم يُغلق.");
            x->p=end+2; continue;
        }
        if(!strncmp(x->p,"<!--",4)){
            const char* end=strstr(x->p,"-->");
            if(!end)rumh_error(x->line,"XML غير صحيح: تعليق لم يُغلق.");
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
    if(depth>256)rumh_error(x->line,"XML متداخل كثيراً (الحد 256).");
    if(*x->p!='<')rumh_error(x->line,"XML غير صحيح: يُنتظر «<».");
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
            rumh_error(x->line,"XML غير صحيح: وسم لم يُغلق."); }
        char* aname=xml_read_name(x);
        xml_skip_ws(x);
        if(*x->p!='='){ free(tag); free(aname);
            rumh_error(x->line,"XML غير صحيح: خاصية بلا «=»."); }
        x->p++; xml_skip_ws(x);
        char quote=*x->p;
        if(quote!='"'&&quote!='\''){ free(tag); free(aname);
            rumh_error(x->line,"XML غير صحيح: قيمة خاصية بلا اقتباس."); }
        x->p++;
        const char* vstart=x->p;
        while(*x->p&&*x->p!=quote)x->p++;
        if(!*x->p){ free(tag); free(aname);
            rumh_error(x->line,"XML غير صحيح: اقتباس لم يُغلق."); }
        char* aval=xml_decode(x,vstart,(size_t)(x->p-vstart));
        x->p++;
        map_set(attrs.map,aname,v_str_own(aval));
        free(aname);
    }
    for(;;){
        if(!*x->p){ free(tag);
            rumh_error(x->line,"XML غير صحيح: عنصر لم يُغلق."); }
        if(!strncmp(x->p,"</",2)){
            x->p+=2;
            char* close_name=xml_read_name(x);
            xml_skip_ws(x);
            if(*x->p!='>'||strcmp(close_name,tag)){
                char msg[512];
                snprintf(msg,sizeof msg,
                    "XML غير صحيح: إغلاق «%s» لا يطابق «%s».",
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
                rumh_error(x->line,"XML غير صحيح: CDATA لم يُغلق."); }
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
        rumh_error(line,"XML غير صحيح: لا يوجد أي عنصر جذر."); }
    Value root=xml_parse_element(&x,0);
    xml_skip_misc(&x);
    if(*x.p){ free(s);
        rumh_error(line,"XML غير صحيح: معطيات زائدة بعد الجذر."); }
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
    if(depth>256)rumh_error(line,"بطاقة XML متداخلة كثيراً (الحد 256).");
    if(v.type!=6&&v.type!=7)
        rumh_error(line,"نص_XML يحتاج إلى بطاقة فيها الوسم.");
    Value tag_v;
    if(!map_get(v.map,"الوسم",&tag_v))
        rumh_error(line,"نص_XML يحتاج إلى بطاقة فيها الوسم.");
    char* tag=value_to_string(tag_v);
    if(!tag[0]){ free(tag);
        rumh_error(line,"وسم XML فارغ."); }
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
        rumh_error(line,"الربط لا يعمل في ملف تنفيذي ثابت: يحتاج إلى dlopen.");
    char* path=value_to_string(path_v);
    dlerror();
    void* h=dlopen(path,RTLD_NOW|RTLD_GLOBAL);
    if(!h){ const char* e=dlerror();
        char msg[1024]; snprintf(msg,sizeof msg,
            "تعذّر فتح المكتبة «%s». تأكد من اسمها ومسارها. (التفاصيل التقنية: %s)",path,e?e:"سبب مجهول");
        free(path); rumh_error(line,msg); }
    free(path);
    for(int i=0;i<FFI_MAX;i++) if(!ffi_handles[i]){
        ffi_handles[i]=h; return v_int(i+1); }
    rumh_error(line,"فتحت مكتبات كثيرة جداً (الحد 64).");
    return v_nil();
}
static void* ffi_lookup(int line,Value handle_v,Value name_v){
    long long id=(long long)as_double(handle_v);
    if(id<1||id>FFI_MAX||!ffi_handles[id-1])
        rumh_error(line,"مقبض المكتبة هذا غير مفتوح أو أُغلق.");
    char* name=value_to_string(name_v);
    dlerror();
    void* fn=dlsym(ffi_handles[id-1],name);
    if(!fn){ const char* e=dlerror();
        char msg[1024]; snprintf(msg,sizeof msg,
            "لم أجد الدالة «%s» في المكتبة. تأكد من اسمها. (التفاصيل التقنية: %s)",name,e?e:"سبب مجهول");
        free(name); rumh_error(line,msg); }
    free(name);
    return fn;
}
static Value rumh_ffi_call_double(int line,Value handle_v,Value name_v,
                                  int nargs,...){
    if(nargs<0||nargs>4)
        rumh_error(line,"ناد_عشري يستقبل حتى 4 وسائط عشرية.");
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
        rumh_error(line,"ناد_صحيح يستقبل حتى 4 وسائط صحيحة.");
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
    if(!out) rumh_error(line,"تعذّرت كتابة في ملف التخزين.");
    for(int i=0;i<m.len;i++){ kv_escape(out,m.keys[i]); fputc('\t',out);
        kv_escape(out,m.vals[i].s); fputc('\n',out); }
    fclose(out);
    if(rename("rumh.kv.tmp",path)!=0) rumh_error(line,"تعذّر حفظ التخزين.");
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
            rumh_error(line,"تعذّر فتح قاعدة التخزين.");
        sqlite3_stmt* st=NULL;
        p_sqlite3_prepare(db,"CREATE TABLE IF NOT EXISTS rumh (k TEXT PRIMARY KEY, v TEXT)",-1,&st,NULL);
        p_sqlite3_step(st); p_sqlite3_finalize(st);
        p_sqlite3_prepare(db,"INSERT OR REPLACE INTO rumh VALUES (?,?)",-1,&st,NULL);
        p_sqlite3_bind_text(st,1,key,-1,(void(*)(void*))-1);
        p_sqlite3_bind_text(st,2,val,-1,(void(*)(void*))-1);
        int rc=p_sqlite3_step(st); p_sqlite3_finalize(st); p_sqlite3_close(db);
        free(val);
        if(rc!=101&&rc!=100) rumh_error(line,"تعذّر تخزين القيمة.");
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
        rumh_error(line,"مكتبة القاعدة تحتاج إلى libsqlite3 ولم نجدها في هذا الجهاز.");
}
static sqlite3* db_lookup(int line,Value h){
    long long id=is_num(h)?(long long)as_double(h):0;
    if(id<1||id>DB_MAX||!db_handles[id-1])
        rumh_error(line,"مقبض القاعدة هذا غير مفتوح أو أُغلق.");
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
        rumh_error(line,"تعذّر فتح قاعدة البيانات. تأكد من المسار."); }
    for(int i=0;i<DB_MAX;i++) if(!db_handles[i]){
        db_handles[i]=db; return v_int(i+1); }
    p_sqlite3_close(db);
    rumh_error(line,"فتحت قواعد كثيرة في نفس الوقت."); return v_nil();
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
        if(rc!=0) rumh_error(line,"تعذّر ربط وسيطاً في الاستعلام."); }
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
            rumh_error(line,"الوسائط المربوطة تعمل مع أمر SQL واحد فقط."); }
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
                rumh_error(line,"كل رأس يجب أن يكون مثل «الاسم: القيمة» بلا سطر جديد."); }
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
        rumh_error(line,"الرؤوس تحتاج إلى قائمة نصوص أو بطاقة.");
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
        snprintf(buf,sizeof buf,"الخادم أعاد خطأً %ld.",status);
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
    if(!c) rumh_error(line,"تعذّر بدء الاتصال بالشبكة.");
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
        rumh_error(line,"تعذّر الاتصال بالرابط. تأكد من الرابط والاتصال."); }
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
        rumh_error(line,"HTTPS يحتاج إلى مكتبة libcurl ولم نجدها في هذا الجهاز. HTTP يعمل.");
    if(strncmp(url,"http://",7))
        rumh_error(line,"الرابط يجب أن يبدأ بـhttp:// أو https://.");
    const char* rest=url+7;
    const char* slash=strchr(rest,'/');
    char hostport[512]; const char* path=slash?slash:"/";
    size_t hn=slash?(size_t)(slash-rest):strlen(rest);
    if(hn>=sizeof hostport) rumh_error(line,"الرابط طويل جداً.");
    memcpy(hostport,rest,hn); hostport[hn]=0;
    char host[512]; char portbuf[16]="80"; const char* port=portbuf;
    snprintf(host,sizeof host,"%s",hostport);
    char* colon=strrchr(host,':');
    if(colon){ *colon=0; snprintf(portbuf,sizeof portbuf,"%s",colon+1); }
    struct addrinfo hints={0},*res=NULL;
    hints.ai_family=AF_UNSPEC; hints.ai_socktype=SOCK_STREAM;
    if(getaddrinfo(host,port,&hints,&res)!=0||!res)
        rumh_error(line,"تعذّر العثور على الخادم. تأكد من الرابط.");
    int sock=-1;
    for(struct addrinfo* ai=res;ai;ai=ai->ai_next){
        sock=socket(ai->ai_family,ai->ai_socktype,ai->ai_protocol);
        if(sock<0) continue;
        rumh_set_sock_timeout(sock,10);
        if(connect(sock,ai->ai_addr,ai->ai_addrlen)==0) break;
        rumh_sock_close_fd(sock); sock=-1;
    }
    freeaddrinfo(res);
    if(sock<0) rumh_error(line,"تعذّر الاتصال بالخادم.");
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
        if(w<=0){ rumh_sock_close_fd(sock); free(req.buf);
            rumh_error(line,"تعذّر إرسال الطلب."); }
        sent+=(size_t)w;
    }
    free(req.buf);
    StrBuf b={0}; char chunk[4096]; ssize_t n;
    while((n=recv(sock,chunk,sizeof chunk,0))>0){
        if(b.len+n+1>b.cap){ while(b.len+n+1>b.cap)b.cap=b.cap?b.cap*2:8192;
            b.buf=realloc(b.buf,b.cap); }
        memcpy(b.buf+b.len,chunk,n); b.len+=n; b.buf[b.len]=0;
    }
    rumh_sock_close_fd(sock);
    if(!b.buf) rumh_error(line,"الخادم لم يردّ.");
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
    if(url_bad(url)){ free(url);
        rumh_error(line,"الرابط فيه مسافة أو سطر جديد. رمّزه قبل الطلب."); }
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
/* ssl غير NULL في الخادم الآمن: القراءة والكتابة عبر TLS،
   وإلا مقبس عادي كما كان */
static int rumh_client_send_all(int cli,void* ssl,const char* data,size_t len){
    size_t sent=0;
    while(sent<len){
        ssize_t r=ssl?(ssize_t)p_SSL_write(ssl,data+sent,(int)(len-sent))
                      :send(cli,data+sent,len-sent,0);
        if(r<=0)return 0;
        sent+=(size_t)r;
    }
    return 1;
}
static void rumh_handle_client(int cli,void* ssl,Env* env,const char** paths,RumhRouteFn* fns,int nroutes,RumhRouteFn fallback,int line){
    rumh_set_sock_timeout(cli,5);
    static char req[262144]; size_t used=0;
    char* hdr_end=NULL; long want_body=0;
    while(used<sizeof(req)-1){
        ssize_t r=ssl?(ssize_t)p_SSL_read(ssl,req+used,
                                          (int)(sizeof(req)-1-used))
                      :recv(cli,req+used,sizeof(req)-1-used,0);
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
    } else body=xstrdup("غير موجود");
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
    rumh_client_send_all(cli,ssl,head,(size_t)hn);
    rumh_client_send_all(cli,ssl,body,strlen(body));
    free(body);
}
/* خدمة اتصال واحد: مصافحة TLS أولاً في الخادم الآمن (فشلها — كطلب
   HTTP عادي على منفذ آمن — يسدّ الاتصال فقط ولا يقتل الخادم) */
static void rumh_serve_one(int cli,void* ssl_ctx,Env* env,
                           const char** paths,RumhRouteFn* fns,
                           int nroutes,RumhRouteFn fallback,int line){
    void* ssl=NULL;
    if(ssl_ctx){
        rumh_set_sock_timeout(cli,5);
        ssl=p_SSL_new(ssl_ctx);
        if(!ssl||!p_SSL_set_fd(ssl,cli)||p_SSL_accept(ssl)!=1){
            if(ssl)p_SSL_free(ssl);
            rumh_sock_close_fd(cli);
            return;
        }
    }
    rumh_handle_client(cli,ssl,env,paths,fns,nroutes,fallback,line);
    if(ssl){
        if(p_SSL_shutdown)p_SSL_shutdown(ssl);
        p_SSL_free(ssl);
    }
    rumh_sock_close_fd(cli);
}
static void rumh_serve_impl(int line,Env* env,int port,void* ssl_ctx,
                            const char** paths,RumhRouteFn* fns,
                            int nroutes,RumhRouteFn fallback){
#ifndef _WIN32
    signal(SIGPIPE,SIG_IGN);
#endif
#ifdef _WIN32
    rumh_winsock_init();
#endif
    int srv=(int)socket(AF_INET,SOCK_STREAM,0);
    if(srv<0)rumh_error(line,"لم يستطع الخادم فتح مقبساً.");
    int one=1; setsockopt(srv,SOL_SOCKET,SO_REUSEADDR,(const char*)&one,sizeof one);
    struct sockaddr_in addr={0};
    addr.sin_family=AF_INET; addr.sin_addr.s_addr=INADDR_ANY;
    addr.sin_port=htons((unsigned short)port);
    if(bind(srv,(struct sockaddr*)&addr,sizeof addr)<0||listen(srv,128)<0){
        char buf[256];
        snprintf(buf,sizeof buf,"لم يستطع الخادم فتح المنفذ %d. ربما المنفذ مستعمل.",port);
        rumh_error(line,buf);
    }
    printf(ssl_ctx?"الخادم الآمن يعمل على المنفذ %d\n"
                  :"الخادم يعمل على المنفذ %d\n",port); fflush(stdout);
#ifndef _WIN32
    signal(SIGCHLD,SIG_IGN); /* لا عمليات زومبي */
#endif
    for(;;){
        int cli=(int)accept(srv,NULL,NULL);
        if(cli<0)continue;
#ifdef _WIN32
        /* لا fork: طلب واحد في كل مرة (حد موثق على Windows) */
        rumh_serve_one(cli,ssl_ctx,env,paths,fns,nroutes,fallback,line);
        continue;
#else
        pid_t pid=fork();
        if(pid==0){
            /* عملية فرعية لكل طلب: تزامن حقيقي، وذاكرة الطلب كلها
               تتحرر بخروج العملية (ساحة ذاكرة لكل طلب) */
            rumh_sock_close_fd(srv);
            rumh_serve_one(cli,ssl_ctx,env,paths,fns,nroutes,fallback,line);
            fflush(NULL);
            _exit(0);
        }
        if(pid>0){ rumh_sock_close_fd(cli); continue; }
        /* فشل fork: خدم الطلب هنا مباشرة */
        rumh_serve_one(cli,ssl_ctx,env,paths,fns,nroutes,fallback,line);
#endif
    }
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
    rumh_serve_impl(line,env,(int)as_double(port_v),NULL,
                    paths,fns,nroutes,fallback);
}
/* خادم HTTPS: OpenSSL بـdlopen (libssl.so.3/libssl.so) بلا ربط -lssl.
   الشهادة والمفتاح ملفا PEM؛ أخطاؤهما عربية وقابلة للالتقاط بـ«حاول»
   كسائر أخطاء التشغيل (rumh_error)، وتُفحص قبل فتح المنفذ. */
static void rumh_serve_tls(int line,Env* env,Value port_v,
                           Value cert_v,Value key_v,int nroutes,...){
    const char* paths[128]; RumhRouteFn fns[128];
    va_list ap; va_start(ap,nroutes);
    for(int i=0;i<nroutes&&i<128;i++){
        paths[i]=va_arg(ap,const char*);
        fns[i]=va_arg(ap,RumhRouteFn);
    }
    RumhRouteFn fallback=va_arg(ap,RumhRouteFn);
    va_end(ap);
    char* cert=value_to_string(cert_v);
    char* key=value_to_string(key_v);
    char buf[1024];
    if(!cert[0]||access(cert,R_OK)!=0){
        snprintf(buf,sizeof buf,
            "ملف شهادة الخادم الآمن «%s» غير موجود. تأكد من المسار، "
            "أو اصنع شهادة ومفتاحاً أولاً.",cert);
        free(cert); free(key); rumh_error(line,buf);
    }
    if(!key[0]||access(key,R_OK)!=0){
        snprintf(buf,sizeof buf,
            "ملف مفتاح الخادم الآمن «%s» غير موجود. تأكد من المسار، "
            "أو اصنع شهادة ومفتاحاً أولاً.",key);
        free(cert); free(key); rumh_error(line,buf);
    }
    if(!ssl_load()||!p_TLS_server_method||!p_SSL_accept
       ||!p_SSL_CTX_use_certificate_chain_file
       ||!p_SSL_CTX_use_PrivateKey_file
       ||!p_SSL_CTX_check_private_key){
        free(cert); free(key);
        rumh_error(line,"الخادم الآمن يحتاج إلى مكتبة OpenSSL (libssl) "
                        "ولم توجد في هذا الجهاز. ثبّتها أو استعمل "
                        "الخادم العادي بلا «آمن».");
    }
    void* ctx=p_SSL_CTX_new(p_TLS_server_method());
    if(!ctx){
        free(cert); free(key);
        rumh_error(line,"فشل إنشاء سياق TLS للخادم الآمن.");
    }
    /* TLS 1.2 على الأقل: SSL_CTRL_SET_MIN_PROTO_VERSION=123، TLS1_2=0x0303 */
    if(p_SSL_CTX_ctrl)p_SSL_CTX_ctrl(ctx,123,0x0303,NULL);
    /* المفتاح قبل الشهادة: تحميله بعدها يفشل أيضاً عند عدم
       التطابق فيُقال «غير صالح» خطأً؛ بهذا الترتيب يفصل
       check_private_key بين المفتاح الفاسد وغير المطابق */
    if(p_SSL_CTX_use_PrivateKey_file(ctx,key,1)!=1){ /* 1=PEM */
        snprintf(buf,sizeof buf,
            "مفتاح الخادم الآمن «%s» غير صالح. تأكد أنه ملف "
            "مفتاح PEM صحيح بلا كلمة سر.",key);
        if(p_SSL_CTX_free)p_SSL_CTX_free(ctx);
        free(cert); free(key); rumh_error(line,buf);
    }
    if(p_SSL_CTX_use_certificate_chain_file(ctx,cert)!=1){
        snprintf(buf,sizeof buf,
            "شهادة الخادم الآمن «%s» غير صالحة. تأكد أنها ملف "
            "شهادة PEM صحيح.",cert);
        if(p_SSL_CTX_free)p_SSL_CTX_free(ctx);
        free(cert); free(key); rumh_error(line,buf);
    }
    if(p_SSL_CTX_check_private_key(ctx)!=1){
        if(p_SSL_CTX_free)p_SSL_CTX_free(ctx);
        free(cert); free(key);
        rumh_error(line,"مفتاح الخادم الآمن لا يطابق الشهادة. "
                        "تأكد أنهما زوج واحد.");
    }
    free(cert); free(key);
    rumh_serve_impl(line,env,(int)as_double(port_v),ctx,
                    paths,fns,nroutes,fallback);
}

/* ===== نظام: سرد مجلد وتشغيل أمر — أصلي بلا Python ===== */
static int cmp_strp(const void* a,const void* b){
    return strcmp(*(char* const*)a,*(char* const*)b);
}
static Value rumh_list_dir(int line,Value path_v){
    if(!is_str(path_v))rumh_need_error(line,"مسار المجلد في «سرد مجلد» يحتاج إلى نص",path_v);
    char* path=value_to_string(path_v);
    DIR* dir=opendir(path[0]?path:".");
    if(!dir){ char buf[512];
        snprintf(buf,sizeof buf,"تعذّر فتح المجلد «%s». تأكد من المسار.",path);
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
    if(!is_str(cmd_v))rumh_need_error(line,"الأمر في «ناتج أمر» يحتاج إلى نص",cmd_v);
    char* cmd=value_to_string(cmd_v);
#ifdef _WIN32
    /* cmd.exe بدل sh؛ الخطأ القياسي يُدمج في الناتج كما POSIX */
    size_t clen=strlen(cmd);
    char* full=malloc(clen+16);
    snprintf(full,clen+16,"%s 2>&1",cmd);
    free(cmd);
    FILE* pp=_popen(full,"rb");
    free(full);
    if(!pp) rumh_error(line,"لم أستطع بدء الأمر.");
    size_t cap=4096,len=0; char* buf=malloc(cap); size_t n;
    while((n=fread(buf+len,1,cap-len-1,pp))>0){ len+=n;
        if(cap-len<1024){ cap*=2; buf=realloc(buf,cap); } }
    buf[len]=0;
    int code=_pclose(pp);
    Value r={0}; r.type=6; r.map=calloc(1,sizeof(Map));
    map_set(r.map,"النص",v_str_own(buf));
    map_set(r.map,"الرمز",v_int(code));
    return r;
#else
    int fds[2];
    if(pipe(fds)!=0){ free(cmd); rumh_error(line,"لم أستطع بدء الأمر."); }
    pid_t pid=fork();
    if(pid<0){ close(fds[0]); close(fds[1]); free(cmd);
        rumh_error(line,"لم أستطع بدء الأمر."); }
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
#endif
}

static void rumh_init_args(int argc,char** argv){
#ifdef _WIN32
    /* طرفية UTF-8 حتى تظهر العربية، وWinsock جاهزة، ووسائط
       سطر الأوامر من Wide حتى لا تنكسر العربية فيها */
    SetConsoleOutputCP(65001);
    SetConsoleCP(65001);
    rumh_winsock_init();
    {
        int wargc=0;
        LPWSTR* wargv=CommandLineToArgvW(GetCommandLineW(),&wargc);
        if(wargv&&wargc>0){
            char** uargv=calloc((size_t)wargc,sizeof(char*));
            for(int i=0;i<wargc;i++){
                int need=WideCharToMultiByte(CP_UTF8,0,wargv[i],-1,
                                             NULL,0,NULL,NULL);
                uargv[i]=malloc((size_t)(need>0?need:1));
                if(need>0) WideCharToMultiByte(CP_UTF8,0,wargv[i],-1,
                                               uargv[i],need,NULL,NULL);
                else uargv[i][0]=0;
            }
            argc=wargc; argv=uargv;
            LocalFree(wargv);
        }
    }
#else
    signal(SIGPIPE,SIG_IGN); /* كتابة لمقبس مسدود خطأ لا قتل */
    /* مكدس كبير للتكرار العميق (منفّذ يشغّل منفّذاً) */
    struct rlimit rl;
    if(getrlimit(RLIMIT_STACK,&rl)==0&&rl.rlim_cur<512*1024*1024){
        rl.rlim_cur=512*1024*1024;
        if(rl.rlim_max!=RLIM_INFINITY&&rl.rlim_cur>rl.rlim_max) rl.rlim_cur=rl.rlim_max;
        setrlimit(RLIMIT_STACK,&rl);
    }
#endif
    global_env=env_new(NULL);
    srand((unsigned)(time(NULL)^getpid()));
    Value args={0}; args.type=5; args.list=calloc(1,sizeof(List));
    for(int i=1;i<argc;i++) list_push(&args,v_str(argv[i]));
    env_define(global_env,"وسائط_البرنامج",args);
    env_define(global_env,"آخر_قيمة",v_nil());
    env_define(global_env,"آخر_اسم",v_nil());
}
static void rumh_init(void){ rumh_init_args(0,NULL); }
/* تشغيل على مكدس كبير: إطارات الدوال الضخمة (محلّل رُمح الذاتي
   بأنماط مكتبته) مئات الكيلوبايتات، وحد مكدس صغير في بيئة المستعمل
   كان يقتل المترجم الذاتي بإشارة صامتة عند الاستيراد الثاني.
   مكدس الخيط لا يخضع لحد مكدس الخيط الرئيسي. */
typedef struct { int (*fn)(int,char**); int argc; char** argv; int rc; } RumhMainArgs;
static void* rumh_main_thread(void* p){
    RumhMainArgs* a=(RumhMainArgs*)p;
    a->rc=a->fn(a->argc,a->argv);
    return NULL;
}
static int rumh_run_big_stack(int (*fn)(int,char**),int argc,char** argv){
#ifndef _WIN32
    struct rlimit rl;
    if(getrlimit(RLIMIT_STACK,&rl)==0&&
       (rl.rlim_cur==RLIM_INFINITY||rl.rlim_cur>=256*1024*1024))
        return fn(argc,argv);
#endif
    pthread_attr_t attr;
    if(pthread_attr_init(&attr)!=0) return fn(argc,argv);
    pthread_attr_setstacksize(&attr,512*1024*1024);
    RumhMainArgs a; a.fn=fn; a.argc=argc; a.argv=argv; a.rc=1;
    pthread_t th;
    if(pthread_create(&th,&attr,rumh_main_thread,&a)!=0){
        pthread_attr_destroy(&attr);
        return fn(argc,argv);
    }
    pthread_join(th,NULL);
    pthread_attr_destroy(&attr);
    return a.rc;
}

/* --- الواجهة الرسومية والصور والصوت ---
   الواجهة: SDL2 تُفتح وقت التشغيل بـdlopen (libSDL2-2.0.so.0) فلا
   اعتماد عند الربط؛ غيابها أو ملف تنفيذي ثابت يعطي خطأ عربياً.
   النص يُرسم بـFreeType (libfreetype.so.6 بـdlopen أيضاً) وخط
   عربي من /usr/share/fonts إن وُجد (NotoSansArabic ثم
   NotoNaskhArabic ثم DejaVuSans؛ أو مسار في RUMH_FONT).
   النص العربي يُشكَّل بأشكال العرض مع وصل الحروف ولا-ألف
   وترتيب بصري مبسّط للمقاطع العربية/اللاتينية (بلا UAX#9
   كامل)؛ و«شكّل» من الواجهة ترجع النص البصري نفسه.
   الصور: PPM (P6/P3) وBMP (24/32) وPNG (zlib بـdlopen).
   الصوت: توليد نغمة WAV وقراءة ترويسة WAV وتشغيلهما
   بـSDL (طابور صوت)؛ غياب SDL خطأ عربي.
   يُلصق هذا القسم داخل rumh_runtime.h بعد utf8_decode وقبل
   #endif الأخيرة. كل الدوال ترجع Value (مقبض/بطاقة/نص/لاشيء). */
#include <sys/stat.h>

/* لون: اسم عربي أو «#rrggbb» */
static void rumh_parse_color(int line,Value v,int* r,int* g,int* b){
    static const struct{const char* name;int r,g,b;} names[]={
        {"أسود",0,0,0},{"أبيض",255,255,255},{"أحمر",255,0,0},
        {"أخضر",0,200,0},{"أزرق",0,0,255},{"أصفر",255,255,0},
        {"رمادي",128,128,128},{"برتقالي",255,128,0},
        {"بنفسجي",128,0,255},{"وردي",255,105,180},
        {"بني",139,69,19},{"سماوي",0,191,255}};
    char* s=value_to_string(v);
    for(size_t i=0;i<sizeof names/sizeof names[0];i++)
        if(!strcmp(s,names[i].name)){
            *r=names[i].r;*g=names[i].g;*b=names[i].b;free(s);return; }
    if(s[0]=='#'&&strlen(s)==7){
        int ok=1,val[3];
        for(int i=0;i<3;i++){ val[i]=0;
            for(int j=0;j<2;j++){ char c=s[1+i*2+j]; int d;
                if(c>='0'&&c<='9')d=c-'0';
                else if(c>='a'&&c<='f')d=c-'a'+10;
                else if(c>='A'&&c<='F')d=c-'A'+10;
                else{ ok=0;break; }
                val[i]=val[i]*16+d; }
            if(!ok)break; }
        if(ok){ *r=val[0];*g=val[1];*b=val[2];free(s);return; } }
    free(s);
    rumh_error(line,"لون غير معروف: اكتب اسماً عربياً (أسود، أبيض، أحمر، أخضر، أزرق، أصفر، رمادي، برتقالي، بنفسجي، وردي، بني، سماوي) أو «#rrggbb».");
}
static int rumh_arg_int(int line,Value v,const char* what){
    if(!is_num(v)){ char buf[256];
        snprintf(buf,sizeof buf,"%s يجب أن يكون عدداً.",what);
        rumh_error(line,buf); }
    return (int)as_double(v);
}

/* --- الواجهة الرسومية: SDL2 بـdlopen --- */
#define GUI_MAX 16
typedef struct{int x,y,w,h;} GuiRect;
static void* gui_lib; static int gui_state; /*0 لم تُفحص 1 تعمل*/
static int (*p_SDL_Init)(unsigned);
static void* (*p_SDL_CreateWindow)(const char*,int,int,int,int,unsigned);
static void* (*p_SDL_CreateRenderer)(void*,int,unsigned);
static int (*p_SDL_SetRenderDrawColor)(void*,unsigned char,unsigned char,unsigned char,unsigned char);
static int (*p_SDL_SetRenderDrawBlendMode)(void*,int);
static int (*p_SDL_RenderClear)(void*);
static int (*p_SDL_RenderFillRect)(void*,const GuiRect*);
static int (*p_SDL_RenderDrawLine)(void*,int,int,int,int);
static int (*p_SDL_RenderDrawPoint)(void*,int,int);
static void (*p_SDL_RenderPresent)(void*);
static int (*p_SDL_PollEvent)(void*);
static void (*p_SDL_Delay)(unsigned);
static void (*p_SDL_DestroyRenderer)(void*);
static void (*p_SDL_DestroyWindow)(void*);
static unsigned (*p_SDL_GetWindowID)(void*);
static const char* (*p_SDL_GetKeyName)(int);
static const char* (*p_SDL_GetError)(void);
static struct{void* win;void* ren;} gui_wins[GUI_MAX];

/* طبقات سفلى (ALSA/X11) تطبع أخطاء إنجليزية مباشرة على stderr
   أثناء تهيئة SDL وفتح الأجهزة؛ نكتمها لحظياً ونعرض خطأ عربياً
   واحداً واضحاً، مع التفاصيل التقنية موسومة عند الحاجة. */
static int rumh_quiet_begin(void){
    fflush(stderr);
    int saved=dup(STDERR_FILENO);
    #ifdef _WIN32
    int devnull=open("NUL",O_WRONLY);
#else
    int devnull=open("/dev/null",O_WRONLY);
#endif
    if(saved>=0&&devnull>=0) dup2(devnull,STDERR_FILENO);
    if(devnull>=0) close(devnull);
    return saved;
}
static void rumh_quiet_end(int saved){
    fflush(stderr);
    if(saved>=0){ dup2(saved,STDERR_FILENO); close(saved); }
}
static void rumh_sdl_error(int line,const char* msg,const char* hint){
    const char* detail=p_SDL_GetError?p_SDL_GetError():NULL;
    char buf[1280];
    if(detail&&*detail)
        snprintf(buf,sizeof buf,"%s %s (التفاصيل التقنية: %s)",
                 msg,hint,detail);
    else
        snprintf(buf,sizeof buf,"%s %s",msg,hint);
    rumh_error(line,buf);
}

static void gui_require(int line){
    if(gui_state==1) return;
    if(is_static_executable())
        rumh_error(line,"الواجهة الرسومية لا تعمل في ملف تنفيذي ثابت: تحتاج إلى dlopen ومكتبة SDL2.");
    gui_lib=dlopen("libSDL2-2.0.so.0",RTLD_NOW);
    if(!gui_lib)
        rumh_error(line,"لم نجد مكتبة SDL2 (libSDL2-2.0.so.0) في هذا الجهاز: ثبّتها لكي تعمل الواجهة الرسومية.");
#define GUI_SYM(name) p_##name=dlsym(gui_lib,#name)
    GUI_SYM(SDL_Init); GUI_SYM(SDL_CreateWindow);
    GUI_SYM(SDL_CreateRenderer); GUI_SYM(SDL_SetRenderDrawColor);
    GUI_SYM(SDL_SetRenderDrawBlendMode); GUI_SYM(SDL_RenderClear);
    GUI_SYM(SDL_RenderFillRect); GUI_SYM(SDL_RenderDrawLine);
    GUI_SYM(SDL_RenderDrawPoint); GUI_SYM(SDL_RenderPresent);
    GUI_SYM(SDL_PollEvent); GUI_SYM(SDL_Delay);
    GUI_SYM(SDL_DestroyRenderer); GUI_SYM(SDL_DestroyWindow);
    GUI_SYM(SDL_GetWindowID); GUI_SYM(SDL_GetKeyName);
    GUI_SYM(SDL_GetError);
#undef GUI_SYM
    if(!p_SDL_Init||!p_SDL_CreateWindow||!p_SDL_CreateRenderer
       ||!p_SDL_SetRenderDrawColor||!p_SDL_RenderClear
       ||!p_SDL_RenderFillRect||!p_SDL_RenderDrawLine
       ||!p_SDL_RenderDrawPoint||!p_SDL_RenderPresent
       ||!p_SDL_PollEvent||!p_SDL_Delay||!p_SDL_DestroyRenderer
       ||!p_SDL_DestroyWindow||!p_SDL_GetWindowID||!p_SDL_GetKeyName
       ||!p_SDL_GetError)
        rumh_error(line,"مكتبة SDL2 في هذا الجهاز تحتاج إلى دوال الواجهة الرسومية.");
    { int quiet=rumh_quiet_begin();
      int rc=p_SDL_Init(0x20); /* SDL_INIT_VIDEO */
      rumh_quiet_end(quiet);
      if(rc!=0)
        rumh_sdl_error(line,"تعذّر بدء الواجهة الرسومية.",
            "تأكد أن شاشة متاحة لهذا الجهاز ثم أعد المحاولة."); }
    gui_state=1;
}
static int gui_lookup(int line,Value h){
    long long id=is_num(h)?(long long)as_double(h):0;
    if(id<1||id>GUI_MAX||!gui_wins[id-1].win)
        rumh_error(line,"مقبض النافذة هذا غير مفتوح أو أُغلق.");
    return (int)id-1;
}
static void gui_set_color(int line,int idx,Value color){
    int r,g,b; rumh_parse_color(line,color,&r,&g,&b);
    p_SDL_SetRenderDrawColor(gui_wins[idx].ren,
        (unsigned char)r,(unsigned char)g,(unsigned char)b,255);
}
static Value rumh_gui_open(int line,Value title,Value w_v,Value h_v){
    gui_require(line);
    int w=rumh_arg_int(line,w_v,"عرض النافذة");
    int h=rumh_arg_int(line,h_v,"ارتفاع النافذة");
    if(w<1||h<1||w>16384||h>16384)
        rumh_error(line,"أبعاد النافذة يجب أن تكون بين 1 و16384.");
    int slot=-1;
    for(int i=0;i<GUI_MAX;i++) if(!gui_wins[i].win){ slot=i;break; }
    if(slot<0) rumh_error(line,"فتحت نوافذ كثيرة جداً (الحد 16).");
    char* t=value_to_string(title);
    /* SDL_WINDOWPOS_CENTERED, SDL_WINDOW_SHOWN */
    int quiet=rumh_quiet_begin();
    void* win=p_SDL_CreateWindow(t,0x2FFF0000,0x2FFF0000,w,h,4);
    free(t);
    if(!win){ rumh_quiet_end(quiet);
        rumh_sdl_error(line,"تعذّر فتح النافذة.",
            "تأكد أن شاشة متاحة لهذا الجهاز ثم أعد المحاولة."); }
    /* معجَّل أولاً، والبرمجي احتياط (يعمل بلا شاشة: dummy) */
    void* ren=p_SDL_CreateRenderer(win,-1,2); /* ACCELERATED */
    if(!ren) ren=p_SDL_CreateRenderer(win,-1,1); /* SOFTWARE */
    rumh_quiet_end(quiet);
    if(!ren){ p_SDL_DestroyWindow(win);
        rumh_sdl_error(line,"تعذّر تجهيز رسم النافذة.",
            "جرّب إغلاق نوافذ أخرى ثم أعد المحاولة."); }
    gui_wins[slot].win=win; gui_wins[slot].ren=ren;
    return v_int(slot+1);
}
static Value rumh_gui_clear(int line,Value win,Value color){
    gui_require(line); int idx=gui_lookup(line,win);
    gui_set_color(line,idx,color);
    p_SDL_RenderClear(gui_wins[idx].ren);
    return v_nil();
}
static Value rumh_gui_rect(int line,Value win,Value x_v,Value y_v,
                           Value w_v,Value h_v,Value color){
    gui_require(line); int idx=gui_lookup(line,win);
    GuiRect rc={rumh_arg_int(line,x_v,"موضع المستطيل"),
                rumh_arg_int(line,y_v,"موضع المستطيل"),
                rumh_arg_int(line,w_v,"عرض المستطيل"),
                rumh_arg_int(line,h_v,"ارتفاع المستطيل")};
    gui_set_color(line,idx,color);
    p_SDL_RenderFillRect(gui_wins[idx].ren,&rc);
    return v_nil();
}
static Value rumh_gui_line(int line,Value win,Value x1_v,Value y1_v,
                           Value x2_v,Value y2_v,Value color){
    gui_require(line); int idx=gui_lookup(line,win);
    gui_set_color(line,idx,color);
    p_SDL_RenderDrawLine(gui_wins[idx].ren,
        rumh_arg_int(line,x1_v,"موضع الخط"),
        rumh_arg_int(line,y1_v,"موضع الخط"),
        rumh_arg_int(line,x2_v,"موضع الخط"),
        rumh_arg_int(line,y2_v,"موضع الخط"));
    return v_nil();
}
static Value rumh_gui_present(int line,Value win){
    gui_require(line); int idx=gui_lookup(line,win);
    p_SDL_RenderPresent(gui_wins[idx].ren);
    return v_nil();
}
static Value rumh_gui_close(int line,Value win){
    gui_require(line); int idx=gui_lookup(line,win);
    p_SDL_DestroyRenderer(gui_wins[idx].ren);
    p_SDL_DestroyWindow(gui_wins[idx].win);
    gui_wins[idx].win=NULL; gui_wins[idx].ren=NULL;
    return v_nil();
}
static Value rumh_gui_delay(int line,Value ms_v){
    int ms=rumh_arg_int(line,ms_v,"مدة الانتظار");
    if(ms<=0) return v_nil();
    if(gui_state==1) p_SDL_Delay((unsigned)ms);
    else usleep((useconds_t)ms*1000); /* بلا SDL: انتظار عادي */
    return v_nil();
}
/* حدث واحد بلا انتظار: «لاشيء» أو «إغلاق» أو «مفتاح:X» أو
   «نقر:X:Y» أو «حركة:X:Y». أحداث نوافذ أخرى تُستهلك وتُهمل. */
static Value rumh_gui_event(int line,Value win){
    gui_require(line); int idx=gui_lookup(line,win);
    unsigned my_id=p_SDL_GetWindowID(gui_wins[idx].win);
    unsigned char ev[64]; /* SDL_Event: 56 بايتاً */
    while(p_SDL_PollEvent(ev)){
        unsigned type; memcpy(&type,ev,4);
        unsigned wid; memcpy(&wid,ev+8,4);
        if(type==0x100) return v_str("إغلاق"); /* SDL_QUIT */
        if(wid!=my_id) continue;
        if(type==0x200){ /* SDL_WINDOWEVENT */
            if(ev[12]==14) return v_str("إغلاق"); /* CLOSE */
            continue; }
        if(type==0x300){ /* SDL_KEYDOWN: keysym.sym عند 20 */
            int sym; memcpy(&sym,ev+20,4);
            const char* name=p_SDL_GetKeyName(sym);
            char buf[128];
            if(name&&*name) snprintf(buf,sizeof buf,"مفتاح:%s",name);
            else snprintf(buf,sizeof buf,"مفتاح:%d",sym);
            return v_str(buf); }
        if(type==0x401||type==0x400){ /* نقر / حركة: x عند 20، y عند 24 */
            int x,y; memcpy(&x,ev+20,4); memcpy(&y,ev+24,4);
            char buf[64]; snprintf(buf,sizeof buf,"%s:%d:%d",
                type==0x401?"نقر":"حركة",x,y);
            return v_str(buf); }
        /* غيرها (رفع مفتاح/زر، عجلة...) نتجاوزه للحدث الموالي */
    }
    return v_str("لاشيء");
}

/* --- تشكيل النص العربي وترتيبه البصري ---
   أشكال عرض (Presentation Forms-B) للحروف العربية الأساسية
   وبعض حروف فارسية/مغاربية، مع وصل لا-ألف، وترتيب بصري
   مبسّط: مقاطع عربية/لاتينية تُعكس عند قاعدة عربية.
   حدّ صريح: ليس UAX#9 كاملاً (لا تضمينات متداخلة ولا
   علامات اتجاه)، والحركات تبقى ملتصقة بحرفها بلا ضبط
   موضع دقيق، وحروف خارج الجدول تبقى كما هي. */
/* أشكال العرض: معزول، أخير، أول، وسط */
static const unsigned rumh_ar_forms[][4]={
    {0xFE80,0,0,0}, /* U+0621 ء */
    {0xFE81,0xFE82,0,0}, /* U+0622 آ */
    {0xFE83,0xFE84,0,0}, /* U+0623 أ */
    {0xFE85,0xFE86,0,0}, /* U+0624 ؤ */
    {0xFE87,0xFE88,0,0}, /* U+0625 إ */
    {0xFE89,0xFE8A,0xFE8B,0xFE8C}, /* U+0626 ئ */
    {0xFE8D,0xFE8E,0,0}, /* U+0627 ا */
    {0xFE8F,0xFE90,0xFE91,0xFE92}, /* U+0628 ب */
    {0xFE93,0xFE94,0,0}, /* U+0629 ة */
    {0xFE95,0xFE96,0xFE97,0xFE98}, /* U+062A ت */
    {0xFE99,0xFE9A,0xFE9B,0xFE9C}, /* U+062B ث */
    {0xFE9D,0xFE9E,0xFE9F,0xFEA0}, /* U+062C ج */
    {0xFEA1,0xFEA2,0xFEA3,0xFEA4}, /* U+062D ح */
    {0xFEA5,0xFEA6,0xFEA7,0xFEA8}, /* U+062E خ */
    {0xFEA9,0xFEAA,0,0}, /* U+062F د */
    {0xFEAB,0xFEAC,0,0}, /* U+0630 ذ */
    {0xFEAD,0xFEAE,0,0}, /* U+0631 ر */
    {0xFEAF,0xFEB0,0,0}, /* U+0632 ز */
    {0xFEB1,0xFEB2,0xFEB3,0xFEB4}, /* U+0633 س */
    {0xFEB5,0xFEB6,0xFEB7,0xFEB8}, /* U+0634 ش */
    {0xFEB9,0xFEBA,0xFEBB,0xFEBC}, /* U+0635 ص */
    {0xFEBD,0xFEBE,0xFEBF,0xFEC0}, /* U+0636 ض */
    {0xFEC1,0xFEC2,0xFEC3,0xFEC4}, /* U+0637 ط */
    {0xFEC5,0xFEC6,0xFEC7,0xFEC8}, /* U+0638 ظ */
    {0xFEC9,0xFECA,0xFECB,0xFECC}, /* U+0639 ع */
    {0xFECD,0xFECE,0xFECF,0xFED0}, /* U+063A غ */
    {0,0,0,0}, /* U+063B ػ */
    {0,0,0,0}, /* U+063C ؼ */
    {0,0,0,0}, /* U+063D ؽ */
    {0,0,0,0}, /* U+063E ؾ */
    {0,0,0,0}, /* U+063F ؿ */
    {0,0,0,0}, /* U+0640 ـ */
    {0xFED1,0xFED2,0xFED3,0xFED4}, /* U+0641 ف */
    {0xFED5,0xFED6,0xFED7,0xFED8}, /* U+0642 ق */
    {0xFED9,0xFEDA,0xFEDB,0xFEDC}, /* U+0643 ك */
    {0xFEDD,0xFEDE,0xFEDF,0xFEE0}, /* U+0644 ل */
    {0xFEE1,0xFEE2,0xFEE3,0xFEE4}, /* U+0645 م */
    {0xFEE5,0xFEE6,0xFEE7,0xFEE8}, /* U+0646 ن */
    {0xFEE9,0xFEEA,0xFEEB,0xFEEC}, /* U+0647 ه */
    {0xFEED,0xFEEE,0,0}, /* U+0648 و */
    {0xFEEF,0xFEF0,0,0}, /* U+0649 ى */
    {0xFEF1,0xFEF2,0xFEF3,0xFEF4}, /* U+064A ي */
};
static const struct{unsigned base;unsigned f[4];} rumh_ar_extra[]={
    {0x067E,{0xFB56,0xFB57,0xFB58,0xFB59}}, /* پ */
    {0x0686,{0xFB7A,0xFB7B,0xFB7C,0xFB7D}}, /* چ */
    {0x06A4,{0xFB6A,0xFB6B,0xFB6C,0xFB6D}}, /* ڤ */
    {0x06A9,{0xFB8E,0xFB8F,0xFB90,0xFB91}}, /* ک */
    {0x06AF,{0xFB92,0xFB93,0xFB94,0xFB95}}, /* گ */
    {0x06CC,{0xFBFC,0xFBFD,0xFBFE,0xFBFF}}, /* ی */
};
static const unsigned* rumh_ar_form(unsigned cp){
    if(cp>=0x621&&cp<=0x64A) return rumh_ar_forms[cp-0x621];
    for(size_t i=0;i<sizeof rumh_ar_extra/sizeof rumh_ar_extra[0];i++)
        if(rumh_ar_extra[i].base==cp) return rumh_ar_extra[i].f;
    return NULL;
}
static int rumh_ar_mark(unsigned cp){
    return (cp>=0x64B&&cp<=0x65F)||cp==0x670
        ||(cp>=0x6D6&&cp<=0x6DC)||(cp>=0x6DF&&cp<=0x6E4)
        ||cp==0x6E7||cp==0x6E8||(cp>=0x6EA&&cp<=0x6ED);
}
static int rumh_ar_can_back(unsigned cp){
    if(cp==0x640||cp==0x200D) return 1; /* تطويل / وصل */
    const unsigned* f=rumh_ar_form(cp);
    return f&&f[1]!=0;
}
static int rumh_ar_can_fwd(unsigned cp){
    if(cp==0x640||cp==0x200D) return 1;
    const unsigned* f=rumh_ar_form(cp);
    return f&&f[2]!=0;
}
/* يشكّل مقطعاً عربياً منطقياً [a,b) ويرجع وحدات بصرية معكوسة
   في out (كل وحدة: حرف مشكّل + حركاته)؛ يرجع عدد الرموز. */
static int rumh_shape_rtl_run(const unsigned* cps,int a,int b,
                              unsigned* out){
    /* وحدات منطقية أولاً: حدودها في starts، ورموزها في tmp */
    unsigned* tmp=malloc(sizeof(unsigned)*((b-a)*2+2));
    int* starts=malloc(sizeof(int)*((b-a)+2));
    int tn=0,units=0;
    for(int i=a;i<b;i++){
        unsigned cp=cps[i];
        if(cp==0x200C||cp==0x200D) continue; /* كسر/وصل: بلا رسم */
        if(rumh_ar_mark(cp)&&units>0){ tmp[tn++]=cp; continue; }
        /* جيران الوصل متجاوزين الحركات، واقفين عند كسر الوصل */
        int join_prev=0,join_next=0;
        for(int j=i-1;j>=a;j--){
            if(rumh_ar_mark(cps[j])) continue;
            if(cps[j]==0x200C) break;
            join_prev=rumh_ar_can_fwd(cps[j])
                      &&rumh_ar_can_back(cp);
            break; }
        int next_i=-1;
        for(int j=i+1;j<b;j++){
            if(rumh_ar_mark(cps[j])) continue;
            if(cps[j]==0x200C) break;
            next_i=j; break; }
        if(next_i>=0)
            join_next=rumh_ar_can_fwd(cp)
                      &&rumh_ar_can_back(cps[next_i]);
        starts[units++]=tn;
        /* لا-ألف: ل + ا/آ/أ/إ في رمز واحد */
        if(cp==0x644&&next_i>=0&&(cps[next_i]==0x627
           ||cps[next_i]==0x622||cps[next_i]==0x623
           ||cps[next_i]==0x625)){
            unsigned lig=cps[next_i]==0x627?(join_prev?0xFEFC:0xFEFB)
                :cps[next_i]==0x622?(join_prev?0xFEF6:0xFEF5)
                :cps[next_i]==0x623?(join_prev?0xFEF8:0xFEF7)
                :(join_prev?0xFEFA:0xFEF9);
            tmp[tn++]=lig;
            for(int j=i+1;j<next_i;j++) tmp[tn++]=cps[j];
            i=next_i; /* حركات الألف تلتصق بالوحدة في الدورة الجاية */
            continue; }
        const unsigned* f=rumh_ar_form(cp);
        unsigned shaped=cp;
        if(f){
            int form=join_prev&&join_next?3:join_prev?1:join_next?2:0;
            shaped=f[form]?f[form]:(f[0]?f[0]:cp); }
        tmp[tn++]=shaped;
    }
    starts[units]=tn;
    int on=0;
    for(int u=units-1;u>=0;u--)
        for(int k=starts[u];k<starts[u+1];k++) out[on++]=tmp[k];
    free(tmp); free(starts);
    return on;
}
/* نص منطقي -> رموز بصرية جاهزة للرسم من اليسار لليمين */
static unsigned* rumh_shape_visual(const char* text,int* out_n){
    int cap=64,n=0; unsigned* cps=malloc(cap*sizeof(unsigned));
    for(const unsigned char* p=(const unsigned char*)text;*p;){
        int adv; unsigned cp=utf8_decode(p,&adv); p+=adv;
        if(n>=cap){ cap*=2; cps=realloc(cps,cap*sizeof(unsigned)); }
        cps[n++]=cp; }
    /* تصنيف: 1 عربي قوي، 2 لاتيني/رقم قوي، 0 محايد */
    int* cls=malloc(sizeof(int)*(n?n:1));
    int base=2;
    for(int i=0;i<n;i++){ unsigned cp=cps[i];
        if((cp>=0x600&&cp<=0x6FF&&!(cp>=0x660&&cp<=0x669)
            &&!(cp>=0x6F0&&cp<=0x6F9))
           ||(cp>=0x750&&cp<=0x77F)||(cp>=0x8A0&&cp<=0x8FF)
           ||(cp>=0xFB50&&cp<=0xFDFF)||(cp>=0xFE70&&cp<=0xFEFF))
            cls[i]=1;
        else if((cp>='0'&&cp<='9')||(cp>='A'&&cp<='Z')
                ||(cp>='a'&&cp<='z')||cp>=0xC0
                ||(cp>=0x660&&cp<=0x669)||(cp>=0x6F0&&cp<=0x6F9))
            cls[i]=2;
        else cls[i]=0;
        if(base==2&&cls[i]==1&&i==0) base=1;
    }
    /* القاعدة: أول حرف قوي */
    for(int i=0;i<n;i++) if(cls[i]){ base=cls[i]; break; }
    for(int i=0;i<n;i++) if(!cls[i]){
        int prev=0,next=0;
        for(int j=i-1;j>=0;j--) if(cls[j]){ prev=cls[j]; break; }
        for(int j=i+1;j<n;j++) if(cls[j]){ next=cls[j]; break; }
        cls[i]=(prev&&prev==next)?prev:base; }
    unsigned* out=malloc(sizeof(unsigned)*(n*2+2));
    int on=0;
    /* مقاطع متجانسة، تُعكس ترتيبها عند قاعدة عربية */
    int runs=0; int* rb=malloc(sizeof(int)*(n+2));
    for(int i=0;i<n;i++) if(i==0||cls[i]!=cls[i-1]) rb[runs++]=i;
    rb[runs]=n;
    for(int r=0;r<runs;r++){
        int idx=base==1?runs-1-r:r;
        int a=rb[idx],b=rb[idx+1];
        if(cls[a]==1) on+=rumh_shape_rtl_run(cps,a,b,out+on);
        else for(int i=a;i<b;i++) out[on++]=cps[i];
    }
    free(cps); free(cls); free(rb);
    *out_n=on;
    return out;
}
static Value rumh_gui_shape(int line,Value text_v){
    (void)line;
    char* text=value_to_string(text_v);
    int n; unsigned* cps=rumh_shape_visual(text,&n);
    free(text);
    char* buf=malloc((size_t)n*4+1); int len=0;
    for(int i=0;i<n;i++) len+=utf8_encode(cps[i],buf+len);
    buf[len]=0; free(cps);
    return v_str_own(buf);
}

/* نص بـFreeType بـdlopen. إزاحات بنى FreeType ثابتة في ABI
   (تُحقَّق من freetype.h): FT_FaceRec.glyph عند 152، وفي
   FT_GlyphSlotRec: advance عند 128 وbitmap عند 152 و
   bitmap_left عند 192 وbitmap_top عند 196؛ وفي FT_Bitmap:
   rows ‏0 وwidth ‏4 وpitch ‏8 وbuffer ‏16 وpixel_mode ‏26. */
static void* ft_lib; static void* ft_face; static int ft_state;
static int (*p_FT_Init_FreeType)(void**);
static int (*p_FT_New_Face)(void*,const char*,long,void**);
static int (*p_FT_Set_Pixel_Sizes)(void*,unsigned,unsigned);
static int (*p_FT_Load_Char)(void*,unsigned long,int);
static char ft_font_path[1024]; static int ft_font_score;
static void ft_scan_fonts(const char* dir,int depth){
    if(depth>4) return;
    DIR* d=opendir(dir); if(!d) return;
    struct dirent* e;
    while((e=readdir(d))!=NULL){
        if(e->d_name[0]=='.') continue;
        char path[1024];
        if(snprintf(path,sizeof path,"%s/%s",dir,e->d_name)>=(int)sizeof path)
            continue;
        struct stat st;
        if(stat(path,&st)!=0) continue;
        if(S_ISDIR(st.st_mode)){ ft_scan_fonts(path,depth+1); continue; }
        const char* n=e->d_name;
        size_t ln=strlen(n);
        if(ln<4||(strcmp(n+ln-4,".ttf")&&strcmp(n+ln-4,".otf")))
            continue;
        int score;
        if(strstr(n,"NotoSansArabic")) score=0;
        else if(strstr(n,"NotoNaskhArabic")) score=100;
        else if(strstr(n,"DejaVuSans")&&!strstr(n,"Mono")
                &&!strstr(n,"Condensed")) score=200;
        else continue;
        if(!strstr(n,"Regular")&&strcmp(n,"DejaVuSans.ttf")) score+=10;
        if(strstr(n,"Bold")||strstr(n,"Oblique")) score+=5;
        if(score<ft_font_score){
            ft_font_score=score;
            snprintf(ft_font_path,sizeof ft_font_path,"%s",path); }
    }
    closedir(d);
}
static void ft_require(int line){
    if(ft_state==1) return;
    if(is_static_executable())
        rumh_error(line,"رسم النص لا يعمل في ملف تنفيذي ثابت: يحتاج إلى dlopen ومكتبة FreeType.");
    ft_lib=dlopen("libfreetype.so.6",RTLD_NOW);
    if(!ft_lib)
        rumh_error(line,"رسم النص يحتاج إلى مكتبة FreeType (libfreetype.so.6) ولم نجدها في هذا الجهاز.");
    p_FT_Init_FreeType=dlsym(ft_lib,"FT_Init_FreeType");
    p_FT_New_Face=dlsym(ft_lib,"FT_New_Face");
    p_FT_Set_Pixel_Sizes=dlsym(ft_lib,"FT_Set_Pixel_Sizes");
    p_FT_Load_Char=dlsym(ft_lib,"FT_Load_Char");
    if(!p_FT_Init_FreeType||!p_FT_New_Face||!p_FT_Set_Pixel_Sizes
       ||!p_FT_Load_Char)
        rumh_error(line,"مكتبة FreeType في هذا الجهاز تحتاج إلى دوال رسم النص.");
    const char* env_font=getenv("RUMH_FONT");
    if(env_font&&*env_font)
        snprintf(ft_font_path,sizeof ft_font_path,"%s",env_font);
    else{ ft_font_score=1<<30; ft_font_path[0]=0;
#ifdef _WIN32
        ft_scan_fonts("C:/Windows/Fonts",0); }
#else
        ft_scan_fonts("/usr/share/fonts",0); }
#endif
    if(!ft_font_path[0])
#ifdef _WIN32
        rumh_error(line,"لم نجد خطاً عربياً في C:/Windows/Fonts (عيّن RUMH_FONT لمسار خط عربي).");
#else
        rumh_error(line,"لم نجد أي خط في /usr/share/fonts (يجب وجود NotoSansArabic أو NotoNaskhArabic أو DejaVuSans، أو عيّن RUMH_FONT).");
#endif
    void* lib=NULL;
    if(p_FT_Init_FreeType(&lib)!=0
       ||p_FT_New_Face(lib,ft_font_path,0,&ft_face)!=0
       ||p_FT_Set_Pixel_Sizes(ft_face,0,24)!=0)
        rumh_error(line,"تعذّر فتح خط رسم النص.");
    ft_state=1;
}
/* (x,y) هي الزاوية العليا اليسرى لكتلة النص، الحجم ~24px.
   النص يُشكَّل ويُرتَّب بصرياً قبل الرسم. */
static Value rumh_gui_text(int line,Value win,Value text_v,
                           Value x_v,Value y_v,Value color){
    gui_require(line); int idx=gui_lookup(line,win);
    ft_require(line);
    int x=rumh_arg_int(line,x_v,"موضع النص");
    int y=rumh_arg_int(line,y_v,"موضع النص");
    int r,g,b; rumh_parse_color(line,color,&r,&g,&b);
    char* text=value_to_string(text_v);
    int n; unsigned* cps=rumh_shape_visual(text,&n);
    free(text);
    void* ren=gui_wins[idx].ren;
    if(p_SDL_SetRenderDrawBlendMode)
        p_SDL_SetRenderDrawBlendMode(ren,1); /* SDL_BLENDMODE_BLEND */
    int baseline=y+20;
    /* الرموز بصرية الترتيب: تُرسم من اليسار لليمين كما هي */
    int cursor=x;
    for(int i=0;i<n;i++){
        if(p_FT_Load_Char(ft_face,cps[i],4)!=0) continue;
        char* slot=*(char**)((char*)ft_face+152);
        long adv_x; memcpy(&adv_x,slot+128,8);
        int adv=(int)(adv_x>>6);
        unsigned rows,width; int pitch,left,top;
        unsigned char* buffer; unsigned char pixel_mode;
        memcpy(&rows,slot+152,4); memcpy(&width,slot+156,4);
        memcpy(&pitch,slot+160,4);
        memcpy(&buffer,slot+168,sizeof buffer);
        pixel_mode=(unsigned char)slot[152+26];
        memcpy(&left,slot+192,4); memcpy(&top,slot+196,4);
        if(buffer) for(unsigned row=0;row<rows;row++){
            const unsigned char* src=buffer+(long)row*pitch;
            for(unsigned col=0;col<width;col++){
                int alpha;
                if(pixel_mode==2) alpha=src[col]; /* GRAY */
                else if(pixel_mode==1) /* MONO */
                    alpha=(src[col>>3]>>(7-(col&7)))&1?255:0;
                else alpha=0;
                if(!alpha) continue;
                p_SDL_SetRenderDrawColor(ren,(unsigned char)r,
                    (unsigned char)g,(unsigned char)b,
                    (unsigned char)alpha);
                p_SDL_RenderDrawPoint(ren,cursor+left+(int)col,
                    baseline-top+(int)row); } }
        cursor+=adv;
    }
    free(cps);
    return v_nil();
}

/* --- الصور: PPM وBMP بـC خالص --- */
#define IMG_MAX_DIM 4096
static Value img_make_card(int line,int w,int h,Value pixels){
    return rumh_card(line,3,"العرض",v_int(w),"الارتفاع",v_int(h),
                     "النقاط",pixels);
}
static Value img_pixel(int line,int r,int g,int b){
    return rumh_list(line,3,v_int(r),v_int(g),v_int(b));
}
static void img_check_dims(int line,long long w,long long h){
    if(w<1||h<1||w>IMG_MAX_DIM||h>IMG_MAX_DIM)
        rumh_error(line,"أبعاد الصورة يجب أن تكون بين 1 و4096 في كل جهة.");
}
/* فكّ بطاقة صورة مع التحقق؛ يرجع قائمة النقاط */
static Value img_unpack(int line,Value img,int* w,int* h){
    if(img.type!=6&&img.type!=7)
        rumh_error(line,"الصورة يجب أن تكون بطاقة فيها العرض والارتفاع والنقاط.");
    Value wv,hv,pv;
    if(!map_get(img.map,"العرض",&wv)||!map_get(img.map,"الارتفاع",&hv)
       ||!map_get(img.map,"النقاط",&pv)||!is_num(wv)||!is_num(hv)
       ||pv.type!=5)
        rumh_error(line,"بطاقة الصورة تحتاج إلى العرض أو الارتفاع أو النقاط.");
    long long W=(long long)as_double(wv),H=(long long)as_double(hv);
    img_check_dims(line,W,H);
    if((long long)pv.list->len!=W*H)
        rumh_error(line,"عدد نقاط الصورة لا يطابق العرض في الارتفاع.");
    *w=(int)W; *h=(int)H;
    return pv;
}
static void img_pixel_rgb(int line,Value px,int* r,int* g,int* b){
    if(px.type!=5||px.list->len<3||!is_num(px.list->items[0])
       ||!is_num(px.list->items[1])||!is_num(px.list->items[2]))
        rumh_error(line,"كل نقطة في الصورة يجب أن تكون قائمة [أحمر، أخضر، أزرق] بأعداد.");
    int v[3];
    for(int i=0;i<3;i++){ v[i]=(int)as_double(px.list->items[i]);
        if(v[i]<0)v[i]=0;
        if(v[i]>255)v[i]=255; }
    *r=v[0];*g=v[1];*b=v[2];
}
static unsigned char* img_read_all(int line,const char* path,size_t* len){
    FILE* f=fopen(path,"rb");
    if(!f) rumh_error(line,"الملف غير موجود أو لا يُقرأ. تأكد من المسار.");
    size_t cap=1<<16,n=0; unsigned char* buf=malloc(cap);
    for(;;){ if(n==cap){ cap*=2; buf=realloc(buf,cap); }
        size_t got=fread(buf+n,1,cap-n,f); n+=got;
        if(got==0) break; }
    fclose(f); *len=n; return buf;
}
static Value img_read_ppm(int line,unsigned char* buf,size_t len){
    int binary=buf[1]=='6';
    size_t pos=2; long vals[3]; int got=0;
    while(got<3){
        while(pos<len&&(buf[pos]==' '||buf[pos]=='\t'||buf[pos]=='\n'
              ||buf[pos]=='\r')) pos++;
        if(pos<len&&buf[pos]=='#'){
            while(pos<len&&buf[pos]!='\n') pos++;
            continue; }
        if(pos>=len||!isdigit(buf[pos]))
            rumh_error(line,"ترويسة PPM غير مفهومة.");
        long v=0;
        while(pos<len&&isdigit(buf[pos])) v=v*10+(buf[pos++]-'0');
        vals[got++]=v; }
    long w=vals[0],h=vals[1],maxval=vals[2];
    img_check_dims(line,w,h);
    if(maxval<1||maxval>65535)
        rumh_error(line,"قيمة اللون القصوى في PPM غير صالحة.");
    Value pixels=rumh_list(line,0);
    if(binary){
        if(pos<len&&(buf[pos]==' '||buf[pos]=='\t'||buf[pos]=='\n'
           ||buf[pos]=='\r')) pos++; /* فاصل واحد بعد الترويسة */
        int bytes=maxval>255?2:1;
        if(len-pos<(size_t)w*h*3*bytes)
            rumh_error(line,"ملف PPM مقطوع: النقاط ناقصة.");
        for(long i=0;i<w*h;i++){ int c[3];
            for(int j=0;j<3;j++){ long v=bytes==1?buf[pos]
                :((long)buf[pos]<<8)|buf[pos+1]; pos+=bytes;
                c[j]=(int)(v*255/maxval); }
            list_push(&pixels,img_pixel(line,c[0],c[1],c[2])); }
    }else{
        for(long i=0;i<w*h;i++){ int c[3];
            for(int j=0;j<3;j++){
                while(pos<len&&!(isdigit(buf[pos]))) pos++;
                if(pos>=len)
                    rumh_error(line,"ملف PPM مقطوع: النقاط ناقصة.");
                long v=0;
                while(pos<len&&isdigit(buf[pos]))
                    v=v*10+(buf[pos++]-'0');
                c[j]=(int)(v*255/maxval); }
            list_push(&pixels,img_pixel(line,c[0],c[1],c[2])); }
    }
    return img_make_card(line,(int)w,(int)h,pixels);
}
static unsigned img_le16(const unsigned char* p){
    return p[0]|((unsigned)p[1]<<8); }
static unsigned long img_le32(const unsigned char* p){
    return p[0]|((unsigned long)p[1]<<8)|((unsigned long)p[2]<<16)
        |((unsigned long)p[3]<<24); }
static Value img_read_bmp(int line,unsigned char* buf,size_t len){
    if(len<54) rumh_error(line,"ملف BMP قصير جداً وغير صالح.");
    unsigned long data_off=img_le32(buf+10);
    unsigned long dib=img_le32(buf+14);
    if(dib<40) rumh_error(line,"صيغة BMP هذه قديمة وغير مدعومة.");
    long w=(long)(int)img_le32(buf+18);
    long h_signed=(long)(int)img_le32(buf+22);
    unsigned planes=img_le16(buf+26),bpp=img_le16(buf+28);
    unsigned long compression=img_le32(buf+30);
    if(planes!=1||(bpp!=24&&bpp!=32)||compression!=0)
        rumh_error(line,"BMP المدعوم هو 24 أو 32 بت بلا ضغط فقط.");
    int top_down=h_signed<0;
    long h=top_down?-h_signed:h_signed;
    img_check_dims(line,w,h);
    size_t stride=((size_t)w*bpp+31)/32*4;
    if(data_off+stride*(size_t)h>len)
        rumh_error(line,"ملف BMP مقطوع: النقاط ناقصة.");
    Value pixels=rumh_list(line,0);
    for(long row=0;row<h;row++){
        long src_row=top_down?row:(h-1-row);
        const unsigned char* p=buf+data_off+src_row*stride;
        for(long col=0;col<w;col++){
            const unsigned char* px=p+col*(bpp/8); /* BGR(A) */
            list_push(&pixels,img_pixel(line,px[2],px[1],px[0])); } }
    return img_make_card(line,(int)w,(int)h,pixels);
}
static Value img_read_png(int line,unsigned char* buf,size_t len);
static Value img_write_png(int line,int w,int h,Value pixels,FILE* f);
static Value img_read_jpeg(int line,unsigned char* buf,size_t len);
static Value rumh_img_read(int line,Value path_v){
    char* path=value_to_string(path_v);
    size_t len; unsigned char* buf=img_read_all(line,path,&len);
    free(path);
    Value r;
    if(len>=2&&buf[0]=='P'&&(buf[1]=='6'||buf[1]=='3'))
        r=img_read_ppm(line,buf,len);
    else if(len>=2&&buf[0]=='B'&&buf[1]=='M')
        r=img_read_bmp(line,buf,len);
    else if(len>=4&&buf[0]==137&&buf[1]=='P'&&buf[2]=='N'&&buf[3]=='G')
        r=img_read_png(line,buf,len);
    else if(len>=2&&buf[0]==0xFF&&buf[1]==0xD8)
        r=img_read_jpeg(line,buf,len);
    else{ free(buf);
        rumh_error(line,"صيغة الصورة غير مدعومة: المدعوم PPM (P6/P3) وBMP وPNG وJPEG فقط.");
        return v_nil(); }
    free(buf);
    return r;
}
static int img_has_ext(const char* path,const char* ext){
    size_t lp=strlen(path),le=strlen(ext);
    if(lp<le) return 0;
    for(size_t i=0;i<le;i++)
        if(tolower((unsigned char)path[lp-le+i])!=ext[i]) return 0;
    return 1;
}
static void img_put_le16(FILE* f,unsigned v){
    fputc(v&255,f); fputc((v>>8)&255,f); }
static void img_put_le32(FILE* f,unsigned long v){
    fputc(v&255,f); fputc((v>>8)&255,f);
    fputc((v>>16)&255,f); fputc((v>>24)&255,f); }
static Value rumh_img_write(int line,Value img,Value path_v){
    int w,h; Value pixels=img_unpack(line,img,&w,&h);
    char* path=value_to_string(path_v);
    int ppm=img_has_ext(path,".ppm"),bmp=img_has_ext(path,".bmp"),
        png=img_has_ext(path,".png");
    if(!ppm&&!bmp&&!png){ free(path);
        rumh_error(line,"امتداد ملف الصورة يجب أن يكون .ppm أو .bmp أو .png."); }
    FILE* f=fopen(path,"wb"); free(path);
    if(!f) rumh_error(line,"تعذّرت كتابة ملف الصورة. تأكد من المسار.");
    if(png){
        img_write_png(line,w,h,pixels,f);
    }else if(ppm){
        fprintf(f,"P6\n%d %d\n255\n",w,h);
        for(int i=0;i<w*h;i++){ int r,g,b;
            img_pixel_rgb(line,pixels.list->items[i],&r,&g,&b);
            fputc(r,f); fputc(g,f); fputc(b,f); }
    }else{
        size_t stride=((size_t)w*24+31)/32*4;
        unsigned long img_size=(unsigned long)(stride*h);
        fputs("BM",f); img_put_le32(f,54+img_size);
        img_put_le32(f,0); img_put_le32(f,54);
        img_put_le32(f,40); img_put_le32(f,(unsigned long)w);
        img_put_le32(f,(unsigned long)h);
        img_put_le16(f,1); img_put_le16(f,24);
        img_put_le32(f,0); img_put_le32(f,img_size);
        img_put_le32(f,2835); img_put_le32(f,2835);
        img_put_le32(f,0); img_put_le32(f,0);
        for(int row=h-1;row>=0;row--){ size_t written=0;
            for(int col=0;col<w;col++){ int r,g,b;
                img_pixel_rgb(line,pixels.list->items[row*w+col],
                              &r,&g,&b);
                fputc(b,f); fputc(g,f); fputc(r,f); written+=3; }
            while(written++<stride) fputc(0,f); }
    }
    if(fclose(f)!=0) rumh_error(line,"لم أستطع إكمال كتابة ملف الصورة.");
    return v_nil();
}
static Value rumh_img_create(int line,Value w_v,Value h_v,Value color){
    int w=rumh_arg_int(line,w_v,"عرض الصورة");
    int h=rumh_arg_int(line,h_v,"ارتفاع الصورة");
    img_check_dims(line,w,h);
    int r,g,b; rumh_parse_color(line,color,&r,&g,&b);
    Value pixels=rumh_list(line,0);
    for(int i=0;i<w*h;i++) list_push(&pixels,img_pixel(line,r,g,b));
    return img_make_card(line,w,h,pixels);
}
static Value rumh_img_gray(int line,Value img){
    int w,h; Value pixels=img_unpack(line,img,&w,&h);
    Value out=rumh_list(line,0);
    for(int i=0;i<w*h;i++){ int r,g,b;
        img_pixel_rgb(line,pixels.list->items[i],&r,&g,&b);
        int lum=(299*r+587*g+114*b+500)/1000;
        list_push(&out,img_pixel(line,lum,lum,lum)); }
    return img_make_card(line,w,h,out);
}
static Value rumh_img_resize(int line,Value img,Value w_v,Value h_v){
    int w,h; Value pixels=img_unpack(line,img,&w,&h);
    int nw=rumh_arg_int(line,w_v,"عرض الصورة الجديد");
    int nh=rumh_arg_int(line,h_v,"ارتفاع الصورة الجديد");
    img_check_dims(line,nw,nh);
    Value out=rumh_list(line,0);
    for(int y=0;y<nh;y++) for(int x=0;x<nw;x++){
        int sx=(int)((long long)x*w/nw),sy=(int)((long long)y*h/nh);
        int r,g,b;
        img_pixel_rgb(line,pixels.list->items[sy*w+sx],&r,&g,&b);
        list_push(&out,img_pixel(line,r,g,b)); }
    return img_make_card(line,nw,nh,out);
}

/* --- PNG: zlib بـdlopen (libz.so.1)، بلا اعتماد ربط ---
   قراءة: أنواع لون 0/2/3/4/6، عمق 8 و16 (يُؤخذ البايت
   الأعلى)، و1/2/4 للرمادي واللوحة؛ فلاتر الصفوف الخمسة؛
   الشفافية تُركَّب على أبيض. حدّ: لا تشابك Adam7.
   كتابة: RGB بعمق 8. غياب libz أو البناء الثابت خطأ عربي. */
static void* png_zlib; static int png_zlib_state;
static int (*p_z_uncompress)(unsigned char*,unsigned long*,
                             const unsigned char*,unsigned long);
static int (*p_z_compress2)(unsigned char*,unsigned long*,
                            const unsigned char*,unsigned long,int);
static unsigned long (*p_z_compressBound)(unsigned long);
static unsigned long (*p_z_crc32)(unsigned long,const unsigned char*,
                                  unsigned);
static void png_require_zlib(int line){
    if(png_zlib_state==1) return;
    if(is_static_executable())
        rumh_error(line,"PNG لا يعمل في ملف تنفيذي ثابت: يحتاج إلى dlopen ومكتبة zlib.");
    png_zlib=dlopen("libz.so.1",RTLD_NOW);
    if(!png_zlib) png_zlib=dlopen("libz.so",RTLD_NOW);
    if(!png_zlib)
        rumh_error(line,"لم نجد مكتبة zlib (libz.so.1) اللازمة لـPNG في هذا الجهاز.");
    p_z_uncompress=dlsym(png_zlib,"uncompress");
    p_z_compress2=dlsym(png_zlib,"compress2");
    p_z_compressBound=dlsym(png_zlib,"compressBound");
    p_z_crc32=dlsym(png_zlib,"crc32");
    if(!p_z_uncompress||!p_z_compress2||!p_z_compressBound||!p_z_crc32)
        rumh_error(line,"مكتبة zlib في هذا الجهاز تحتاج إلى دوال PNG.");
    png_zlib_state=1;
}
static unsigned long png_be32(const unsigned char* p){
    return ((unsigned long)p[0]<<24)|((unsigned long)p[1]<<16)
        |((unsigned long)p[2]<<8)|p[3]; }
static int png_paeth(int a,int b,int c){
    int p=a+b-c,pa=abs(p-a),pb=abs(p-b),pc=abs(p-c);
    return pa<=pb&&pa<=pc?a:pb<=pc?b:c; }
static Value img_read_png(int line,unsigned char* buf,size_t len){
    png_require_zlib(line);
    static const unsigned char sig[8]={137,80,78,71,13,10,26,10};
    if(len<8||memcmp(buf,sig,8))
        rumh_error(line,"هذا الملف ليس PNG صالحاً (التوقيع خاطئ).");
    long w=0,h=0; int depth=0,ctype=-1,interlace=0,have_ihdr=0;
    unsigned char palette[256][3]; int palette_n=0;
    unsigned char* idat=NULL; size_t idat_len=0,idat_cap=0;
    size_t pos=8;
    while(pos+12<=len){
        unsigned long clen=png_be32(buf+pos);
        const unsigned char* type=buf+pos+4;
        if(pos+12+clen>len){ free(idat);
            rumh_error(line,"ملف PNG مقطوع: قطعة ناقصة."); }
        const unsigned char* data=buf+pos+8;
        if(!memcmp(type,"IHDR",4)&&clen>=13){
            w=(long)png_be32(data); h=(long)png_be32(data+4);
            depth=data[8]; ctype=data[9]; interlace=data[12];
            have_ihdr=1; }
        else if(!memcmp(type,"PLTE",4)){
            palette_n=(int)(clen/3);
            if(palette_n>256) palette_n=256;
            memcpy(palette,data,(size_t)palette_n*3); }
        else if(!memcmp(type,"IDAT",4)){
            if(idat_len+clen>idat_cap){
                idat_cap=(idat_len+clen)*2+64;
                idat=realloc(idat,idat_cap); }
            memcpy(idat+idat_len,data,clen); idat_len+=clen; }
        else if(!memcmp(type,"IEND",4)) break;
        pos+=12+clen; }
    if(!have_ihdr||!idat_len){ free(idat);
        rumh_error(line,"ملف PNG ينقصه الترويسة أو البيانات."); }
    img_check_dims(line,w,h);
    if(interlace){ free(idat);
        rumh_error(line,"PNG المتشابك (Adam7) غير مدعوم بعد: احفظه بلا تشابك."); }
    int channels=ctype==0?1:ctype==2?3:ctype==3?1:ctype==4?2
                :ctype==6?4:-1;
    int depth_ok=channels>0&&((ctype==0||ctype==3)
        ?(depth==1||depth==2||depth==4||depth==8||depth==16)
        :(depth==8||depth==16));
    if(!depth_ok){ free(idat);
        rumh_error(line,"نوع لون أو عمق PNG هذا غير مدعوم."); }
    if(ctype==3&&!palette_n){ free(idat);
        rumh_error(line,"PNG باللوحة ينقصه اللوحة (PLTE)."); }
    size_t row_bytes=((size_t)w*channels*depth+7)/8;
    unsigned long raw_len=(unsigned long)((row_bytes+1)*(size_t)h);
    unsigned char* raw=malloc(raw_len);
    unsigned long got=raw_len;
    int zr=p_z_uncompress(raw,&got,idat,idat_len);
    free(idat);
    if(zr!=0||got!=raw_len){ free(raw);
        rumh_error(line,"بيانات PNG المضغوطة لم تُفكّ: الملف فاسد؟"); }
    /* فك فلاتر الصفوف في المكان نفسه */
    size_t bpp=(size_t)((channels*depth+7)/8); /* بايتات لكل نقطة */
    for(long y=0;y<h;y++){
        unsigned char* row=raw+(size_t)y*(row_bytes+1);
        int filter=row[0]; unsigned char* cur=row+1;
        unsigned char* prev=y?raw+(size_t)(y-1)*(row_bytes+1)+1:NULL;
        if(filter>4){ free(raw);
            rumh_error(line,"فلتر صف PNG غير معروف."); }
        for(size_t i=0;i<row_bytes;i++){
            int a=i>=bpp?cur[i-bpp]:0;
            int b=prev?prev[i]:0;
            int c=(prev&&i>=bpp)?prev[i-bpp]:0;
            int v=cur[i];
            if(filter==1) v+=a;
            else if(filter==2) v+=b;
            else if(filter==3) v+=(a+b)/2;
            else if(filter==4) v+=png_paeth(a,b,c);
            cur[i]=(unsigned char)(v&255); } }
    Value pixels=rumh_list(line,0);
    for(long y=0;y<h;y++){
        const unsigned char* row=raw+(size_t)y*(row_bytes+1)+1;
        for(long x=0;x<w;x++){
            int comp[4]={0,0,0,255};
            if(depth==16){
                const unsigned char* px=row+((size_t)x*channels)*2;
                for(int k=0;k<channels;k++) comp[k]=px[k*2]; }
            else if(depth==8){
                const unsigned char* px=row+(size_t)x*channels;
                for(int k=0;k<channels;k++) comp[k]=px[k]; }
            else{ /* 1/2/4 بت: قيمة واحدة لكل نقطة */
                size_t bit=(size_t)x*depth;
                int v=(row[bit/8]>>(8-depth-(bit%8)))
                      &((1<<depth)-1);
                comp[0]=ctype==3?v:v*255/((1<<depth)-1); }
            int r,g,b;
            if(ctype==3){
                if(comp[0]>=palette_n){ free(raw);
                    rumh_error(line,"مؤشر لون PNG خارج اللوحة."); }
                r=palette[comp[0]][0]; g=palette[comp[0]][1];
                b=palette[comp[0]][2]; }
            else if(ctype==0){ r=g=b=comp[0]; }
            else if(ctype==4){ /* رمادي+شفافية على أبيض */
                int a=comp[1];
                r=g=b=(comp[0]*a+255*(255-a))/255; }
            else if(ctype==6){ /* RGBA على أبيض */
                int a=comp[3];
                r=(comp[0]*a+255*(255-a))/255;
                g=(comp[1]*a+255*(255-a))/255;
                b=(comp[2]*a+255*(255-a))/255; }
            else{ r=comp[0]; g=comp[1]; b=comp[2]; }
            list_push(&pixels,img_pixel(line,r,g,b)); } }
    free(raw);
    return img_make_card(line,(int)w,(int)h,pixels);
}
static void png_put_be32(FILE* f,unsigned long v){
    fputc((int)(v>>24)&255,f); fputc((int)(v>>16)&255,f);
    fputc((int)(v>>8)&255,f); fputc((int)v&255,f); }
static void png_write_chunk(int line,FILE* f,const char* type,
                            const unsigned char* data,unsigned long n){
    png_put_be32(f,n); fputs(type,f);
    if(n) fwrite(data,1,n,f);
    unsigned long crc=p_z_crc32(0,(const unsigned char*)type,4);
    if(n) crc=p_z_crc32(crc,data,(unsigned)n);
    png_put_be32(f,crc);
    (void)line;
}
static Value img_write_png(int line,int w,int h,Value pixels,FILE* f){
    png_require_zlib(line);
    static const unsigned char sig[8]={137,80,78,71,13,10,26,10};
    fwrite(sig,1,8,f);
    unsigned char ihdr[13];
    ihdr[0]=(w>>24)&255; ihdr[1]=(w>>16)&255;
    ihdr[2]=(w>>8)&255; ihdr[3]=w&255;
    ihdr[4]=(h>>24)&255; ihdr[5]=(h>>16)&255;
    ihdr[6]=(h>>8)&255; ihdr[7]=h&255;
    ihdr[8]=8; ihdr[9]=2; ihdr[10]=0; ihdr[11]=0; ihdr[12]=0;
    png_write_chunk(line,f,"IHDR",ihdr,13);
    size_t raw_len=(size_t)h*(1+(size_t)w*3);
    unsigned char* raw=malloc(raw_len);
    for(int y=0;y<h;y++){
        unsigned char* row=raw+(size_t)y*(1+(size_t)w*3);
        row[0]=0; /* بلا فلتر */
        for(int x=0;x<w;x++){ int r,g,b;
            img_pixel_rgb(line,pixels.list->items[y*w+x],&r,&g,&b);
            row[1+x*3]=(unsigned char)r;
            row[2+x*3]=(unsigned char)g;
            row[3+x*3]=(unsigned char)b; } }
    unsigned long comp_len=p_z_compressBound((unsigned long)raw_len);
    unsigned char* comp=malloc(comp_len);
    int zr=p_z_compress2(comp,&comp_len,raw,(unsigned long)raw_len,6);
    free(raw);
    if(zr!=0){ free(comp);
        rumh_error(line,"تعذّر ضغط بيانات PNG."); }
    png_write_chunk(line,f,"IDAT",comp,comp_len);
    free(comp);
    png_write_chunk(line,f,"IEND",NULL,0);
    return v_nil();
}

/* --- JPEG: قراءة فقط بـlibjpeg عبر dlopen، بلا اعتماد ربط ---
   بلا ترويسة jpeglib.h: بنية فك الضغط تُخصَّص بسخاء، وإصدار
   الواجهة وحجم البنية يُكتشفان بتجربة الأزواج حتى يقبل
   jpeg_CreateDecompress (يرفض أي زوج غير مطابق بخطأ يلتقطه
   setjmp)، والأبعاد والمكونات من إزاحات ثابتة في أول البنية
   (العرض 48، الارتفاع 52، مكونات الإدخال 56) منذ v6b.
   الخرج الافتراضي RGB للملون ورمادي للأحادي. حدود: لا CMYK
   (4 مكونات)، ولا كتابة JPEG، وغياب libjpeg أو البناء الثابت
   خطأ عربي يلتقطه «حاول». */
static void* jpeg_lib; static int jpeg_lib_state;
static void* (*p_jpeg_std_error)(void*);
static void (*p_jpeg_create)(void*,int,size_t);
static void (*p_jpeg_mem_src)(void*,unsigned char*,unsigned long);
static int (*p_jpeg_read_header)(void*,int);
static int (*p_jpeg_start)(void*);
static unsigned (*p_jpeg_read_scanlines)(void*,unsigned char**,unsigned);
static int (*p_jpeg_finish)(void*);
static void (*p_jpeg_destroy)(void*);
static jmp_buf jpeg_jb;
static void jpeg_err_exit(void* cinfo){ (void)cinfo; longjmp(jpeg_jb,1); }
static void jpeg_quiet(void* cinfo,int level){ (void)cinfo; (void)level; }
static void jpeg_require_lib(int line){
    if(jpeg_lib_state==1) return;
    if(is_static_executable())
        rumh_error(line,"JPEG لا يعمل في ملف تنفيذي ثابت: يحتاج إلى dlopen ومكتبة libjpeg.");
    const char* names[]={"libjpeg.so.8","libjpeg.so.62","libjpeg.so.7",
                         "libjpeg.so",NULL};
    for(int i=0;names[i]&&!jpeg_lib;i++)
        jpeg_lib=dlopen(names[i],RTLD_NOW);
    if(!jpeg_lib)
        rumh_error(line,"لم نجد مكتبة libjpeg اللازمة لقراءة JPEG في هذا الجهاز.");
    p_jpeg_std_error=dlsym(jpeg_lib,"jpeg_std_error");
    p_jpeg_create=dlsym(jpeg_lib,"jpeg_CreateDecompress");
    p_jpeg_mem_src=dlsym(jpeg_lib,"jpeg_mem_src");
    p_jpeg_read_header=dlsym(jpeg_lib,"jpeg_read_header");
    p_jpeg_start=dlsym(jpeg_lib,"jpeg_start_decompress");
    p_jpeg_read_scanlines=dlsym(jpeg_lib,"jpeg_read_scanlines");
    p_jpeg_finish=dlsym(jpeg_lib,"jpeg_finish_decompress");
    p_jpeg_destroy=dlsym(jpeg_lib,"jpeg_destroy_decompress");
    if(!p_jpeg_std_error||!p_jpeg_create||!p_jpeg_mem_src
       ||!p_jpeg_read_header||!p_jpeg_start||!p_jpeg_read_scanlines
       ||!p_jpeg_finish||!p_jpeg_destroy)
        rumh_error(line,"مكتبة libjpeg في هذا الجهاز تحتاج إلى دوال فك JPEG.");
    jpeg_lib_state=1;
}
static Value img_read_jpeg(int line,unsigned char* buf,size_t len){
    jpeg_require_lib(line);
    char* cinfo=calloc(1,8192);
    char* err=calloc(1,1024);
    unsigned char* volatile row=NULL;
    volatile int created=0;
    /* اكتشاف إصدار الواجهة وحجم البنية: الزوج المطابق وحده ينجح */
    static const int versions[]={80,70,62};
    for(volatile int vi=0;vi<3&&!created;vi++)
        for(volatile size_t sz=400;sz<=900&&!created;sz+=8){
            memset(cinfo,0,8192); memset(err,0,1024);
            p_jpeg_std_error(err);
            memcpy(cinfo,&err,sizeof err);
            void* fn=(void*)jpeg_err_exit; memcpy(err,&fn,sizeof fn);
            fn=(void*)jpeg_quiet; memcpy(err+sizeof fn,&fn,sizeof fn);
            if(setjmp(jpeg_jb)==0){
                p_jpeg_create(cinfo,versions[vi],sz);
                created=1;
            }
        }
    if(!created){
        free(cinfo); free(err);
        rumh_error(line,"مكتبة libjpeg في هذا الجهاز بإصدار لا نعرفه.");
        return v_nil();
    }
    /* إعادة تسليح setjmp للفك: سياق الاكتشاف الداخلي انتهى */
    if(setjmp(jpeg_jb)){
        p_jpeg_destroy(cinfo);
        free(row); free(cinfo); free(err);
        rumh_error(line,"هذا الملف ليس JPEG صالحاً أو هو مقطوع: لم أستطع فكّه.");
        return v_nil();
    }
    p_jpeg_mem_src(cinfo,buf,(unsigned long)len);
    if(p_jpeg_read_header(cinfo,1)!=1)
        longjmp(jpeg_jb,1);
    unsigned w,h; int comps;
    memcpy(&w,cinfo+48,4); memcpy(&h,cinfo+52,4);
    memcpy(&comps,cinfo+56,4);
    if(comps!=1&&comps!=3){
        p_jpeg_destroy(cinfo); free(cinfo); free(err);
        rumh_error(line,"JPEG بـCMYK (4 مكونات) غير مدعوم بعد: حوّله إلى RGB أولاً.");
        return v_nil();
    }
    if(w<1||h<1||w>IMG_MAX_DIM||h>IMG_MAX_DIM){
        p_jpeg_destroy(cinfo); free(cinfo); free(err);
        rumh_error(line,"أبعاد الصورة يجب أن تكون بين 1 و4096 في كل جهة.");
        return v_nil();
    }
    p_jpeg_start(cinfo);
    row=malloc((size_t)w*comps);
    Value pixels=rumh_list(line,0);
    for(unsigned y=0;y<h;y++){
        unsigned char* rp=row;
        if(p_jpeg_read_scanlines(cinfo,&rp,1)!=1)
            longjmp(jpeg_jb,1);
        for(unsigned x=0;x<w;x++){
            if(comps==1){
                int v=row[x];
                list_push(&pixels,img_pixel(line,v,v,v));
            }else
                list_push(&pixels,img_pixel(line,row[x*3],row[x*3+1],
                                            row[x*3+2]));
        }
    }
    p_jpeg_finish(cinfo);
    p_jpeg_destroy(cinfo);
    free(row); free(cinfo); free(err);
    return img_make_card(line,(int)w,(int)h,pixels);
}

/* --- الصوت: WAV بـC خالص --- */
static void aud_put_le16(FILE* f,unsigned v){
    fputc(v&255,f); fputc((v>>8)&255,f); }
static void aud_put_le32(FILE* f,unsigned long v){
    fputc(v&255,f); fputc((v>>8)&255,f);
    fputc((v>>16)&255,f); fputc((v>>24)&255,f); }
/* نغمة جيبية 16 بت أحادي القناة 44100Hz مع خفوت في الطرفين؛
   يرجع عدد العينات. */
static Value rumh_audio_tone(int line,Value path_v,Value freq_v,
                             Value seconds_v){
    if(!is_num(freq_v)||!is_num(seconds_v))
        rumh_error(line,"تردد النغمة ومدتها يجب أن يكونا عددين.");
    double freq=as_double(freq_v),seconds=as_double(seconds_v);
    if(freq<=0||freq>20000)
        rumh_error(line,"تردد النغمة يجب أن يكون بين 1 و20000 هرتز.");
    if(seconds<=0||seconds>3600)
        rumh_error(line,"مدة النغمة يجب أن تكون بين 0 و3600 ثانية.");
    long long n=(long long)llround(seconds*44100.0);
    if(n<1) n=1;
    char* path=value_to_string(path_v);
    FILE* f=fopen(path,"wb"); free(path);
    if(!f) rumh_error(line,"تعذّرت كتابة ملف الصوت. تأكد من المسار.");
    unsigned long data_size=(unsigned long)(n*2);
    fputs("RIFF",f); aud_put_le32(f,36+data_size); fputs("WAVE",f);
    fputs("fmt ",f); aud_put_le32(f,16); aud_put_le16(f,1); /* PCM */
    aud_put_le16(f,1); aud_put_le32(f,44100);
    aud_put_le32(f,44100*2); aud_put_le16(f,2); aud_put_le16(f,16);
    fputs("data",f); aud_put_le32(f,data_size);
    long long fade=n<882?n/2:441; /* 10ms في كل طرف */
    for(long long i=0;i<n;i++){
        double env=1.0;
        if(fade>0&&i<fade) env=(double)i/fade;
        else if(fade>0&&i>=n-fade) env=(double)(n-1-i)/fade;
        double s=sin(2.0*3.141592653589793*freq*(double)i/44100.0);
        long v=lround(0.8*32767.0*env*s);
        if(v>32767)v=32767;
        if(v<-32768)v=-32768;
        aud_put_le16(f,(unsigned)(v&0xFFFF)); }
    if(fclose(f)!=0) rumh_error(line,"لم أستطع إكمال كتابة ملف الصوت.");
    return v_int(n);
}
static Value rumh_audio_info(int line,Value path_v){
    char* path=value_to_string(path_v);
    size_t len; unsigned char* buf=img_read_all(line,path,&len);
    free(path);
    if(len<44||memcmp(buf,"RIFF",4)||memcmp(buf+8,"WAVE",4)){
        free(buf);
        rumh_error(line,"هذا الملف ليس WAV صالحاً."); }
    unsigned channels=0,bits=0; unsigned long rate=0;
    unsigned long data_size=0; int have_fmt=0,have_data=0;
    size_t pos=12;
    while(pos+8<=len){
        unsigned long chunk=img_le32(buf+pos+4);
        if(!memcmp(buf+pos,"fmt ",4)&&chunk>=16&&pos+8+16<=len){
            channels=img_le16(buf+pos+10);
            rate=img_le32(buf+pos+12);
            bits=img_le16(buf+pos+22);
            have_fmt=1; }
        else if(!memcmp(buf+pos,"data",4)){
            data_size=chunk; have_data=1;
            if(pos+8+data_size>len) data_size=len-(pos+8); }
        if(chunk>len) break;
        pos+=8+chunk+(chunk&1); }
    free(buf);
    if(!have_fmt||!have_data||!channels||!rate||!bits)
        rumh_error(line,"ملف WAV ينقصه معلومات الصوت أو البيانات.");
    unsigned long samples=data_size/(channels*(bits/8));
    return rumh_card(line,4,
        "التردد",v_int((long long)rate),
        "القنوات",v_int(channels),
        "المدة",v_double((double)samples/(double)rate),
        "العينات",v_int((long long)samples));
}

/* --- تشغيل الصوت: SDL بـdlopen وطابور صوت ---
   شغّل ملف WAV (PCM ‏8/16/24/32 أو float32، قناة أو
   قناتان) أو نغمة مولّدة؛ ينتظر حتى يفرغ الطابور ويرجع
   عدد العينات لكل قناة. بلا SDL أو في ثابت: خطأ عربي. */
static int aud_state;
static int (*p_SDL_InitSubSystem)(unsigned);
static unsigned (*p_SDL_OpenAudioDevice)(const char*,int,
    const void*,void*,int);
static int (*p_SDL_QueueAudio)(unsigned,const void*,unsigned);
static void (*p_SDL_PauseAudioDevice)(unsigned,int);
static unsigned (*p_SDL_GetQueuedAudioSize)(unsigned);
static void (*p_SDL_CloseAudioDevice)(unsigned);
static void aud_require(int line){
    if(aud_state==1) return;
    if(is_static_executable())
        rumh_error(line,"تشغيل الصوت لا يعمل في ملف تنفيذي ثابت: يحتاج إلى dlopen ومكتبة SDL2.");
    if(!gui_lib) gui_lib=dlopen("libSDL2-2.0.so.0",RTLD_NOW);
    if(!gui_lib)
        rumh_error(line,"لم نجد مكتبة SDL2 (libSDL2-2.0.so.0) اللازمة لتشغيل الصوت في هذا الجهاز.");
#define AUD_SYM(name) p_##name=dlsym(gui_lib,#name)
    AUD_SYM(SDL_InitSubSystem); AUD_SYM(SDL_OpenAudioDevice);
    AUD_SYM(SDL_QueueAudio); AUD_SYM(SDL_PauseAudioDevice);
    AUD_SYM(SDL_GetQueuedAudioSize); AUD_SYM(SDL_CloseAudioDevice);
    if(!p_SDL_Delay) AUD_SYM(SDL_Delay);
    if(!p_SDL_GetError) AUD_SYM(SDL_GetError);
#undef AUD_SYM
    if(!p_SDL_InitSubSystem||!p_SDL_OpenAudioDevice||!p_SDL_QueueAudio
       ||!p_SDL_PauseAudioDevice||!p_SDL_GetQueuedAudioSize
       ||!p_SDL_CloseAudioDevice)
        rumh_error(line,"مكتبة SDL2 في هذا الجهاز تحتاج إلى دوال الصوت.");
    { int quiet=rumh_quiet_begin();
      int rc=p_SDL_InitSubSystem(0x10); /* SDL_INIT_AUDIO */
      rumh_quiet_end(quiet);
      if(rc!=0)
        rumh_sdl_error(line,"تعذّر بدء الصوت.",
            "تأكد أن جهازاً صوتياً موصولاً بهذا الجهاز ثم أعد المحاولة."); }
    aud_state=1;
}
/* يشغّل عينات S16 متداخلة القنوات وينتظر نهايتها */
static Value aud_play_s16(int line,const short* samples,
                          long long frames,int channels,int rate){
    aud_require(line);
    unsigned char spec[32]; memset(spec,0,sizeof spec);
    int freq=rate; memcpy(spec,&freq,4);
    unsigned short fmt=0x8010; memcpy(spec+4,&fmt,2); /* S16SYS */
    spec[6]=(unsigned char)channels;
    unsigned short chunk=4096; memcpy(spec+8,&chunk,2);
    int quiet=rumh_quiet_begin();
    unsigned dev=p_SDL_OpenAudioDevice(NULL,0,spec,NULL,0);
    rumh_quiet_end(quiet);
    if(!dev)
        rumh_sdl_error(line,"تعذّر فتح جهاز الصوت.",
            "تأكد أن جهازاً صوتياً موصولاً بهذا الجهاز ثم أعد المحاولة.");
    unsigned bytes=(unsigned)(frames*channels*2);
    if(p_SDL_QueueAudio(dev,samples,bytes)!=0){
        p_SDL_CloseAudioDevice(dev);
        rumh_error(line,"تعذّر دفع الصوت لطابور SDL."); }
    p_SDL_PauseAudioDevice(dev,0);
    double seconds=rate?(double)frames/rate:0;
    long long waited_ms=0;
    long long limit_ms=(long long)(seconds*1000)+10000;
    while(p_SDL_GetQueuedAudioSize(dev)>0){
        if(waited_ms>limit_ms) break;
        if(p_SDL_Delay) p_SDL_Delay(10); else usleep(10000);
        waited_ms+=10; }
    p_SDL_CloseAudioDevice(dev);
    return v_int(frames);
}
static Value rumh_audio_play(int line,Value path_v){
    char* path=value_to_string(path_v);
    size_t len; unsigned char* buf=img_read_all(line,path,&len);
    free(path);
    if(len<44||memcmp(buf,"RIFF",4)||memcmp(buf+8,"WAVE",4)){
        free(buf); rumh_error(line,"هذا الملف ليس WAV صالحاً."); }
    unsigned format=0,channels=0,bits=0; unsigned long rate=0;
    const unsigned char* data=NULL; unsigned long data_size=0;
    size_t pos=12;
    while(pos+8<=len){
        unsigned long chunk=img_le32(buf+pos+4);
        if(!memcmp(buf+pos,"fmt ",4)&&chunk>=16&&pos+24<=len){
            format=img_le16(buf+pos+8);
            channels=img_le16(buf+pos+10);
            rate=img_le32(buf+pos+12);
            bits=img_le16(buf+pos+22); }
        else if(!memcmp(buf+pos,"data",4)){
            data=buf+pos+8; data_size=chunk;
            if(pos+8+data_size>len) data_size=len-(pos+8); }
        if(chunk>len) break;
        pos+=8+chunk+(chunk&1); }
    if(!data||!channels||channels>2||!rate
       ||!((format==1&&(bits==8||bits==16||bits==24||bits==32))
           ||(format==3&&bits==32))){
        free(buf);
        rumh_error(line,"تشغيل WAV يدعم PCM ‏8/16/24/32 أو float32 بقناة أو قناتين فقط."); }
    long long frames=(long long)(data_size/(channels*(bits/8)));
    short* samples=malloc(sizeof(short)*(size_t)(frames*channels+1));
    for(long long i=0;i<frames*channels;i++){
        long v;
        if(format==3){ float fv; memcpy(&fv,data+i*4,4);
            v=lround(fv*32767.0); }
        else if(bits==8) v=((int)data[i]-128)*256;
        else if(bits==16) v=(short)img_le16(data+i*2);
        else if(bits==24){ int x=data[i*3]|(data[i*3+1]<<8)
                |(data[i*3+2]<<16);
            if(x&0x800000) x-=0x1000000;
            v=x>>8; }
        else v=(int)img_le32(data+i*4)>>16;
        if(v>32767)v=32767;
        if(v<-32768)v=-32768;
        samples[i]=(short)v; }
    free(buf);
    Value r=aud_play_s16(line,samples,frames,(int)channels,(int)rate);
    free(samples);
    return r;
}
static Value rumh_audio_play_tone(int line,Value freq_v,Value seconds_v){
    if(!is_num(freq_v)||!is_num(seconds_v))
        rumh_error(line,"تردد النغمة ومدتها يجب أن يكونا عددين.");
    double freq=as_double(freq_v),seconds=as_double(seconds_v);
    if(freq<=0||freq>20000)
        rumh_error(line,"تردد النغمة يجب أن يكون بين 1 و20000 هرتز.");
    if(seconds<=0||seconds>3600)
        rumh_error(line,"مدة النغمة يجب أن تكون بين 0 و3600 ثانية.");
    long long n=(long long)llround(seconds*44100.0);
    if(n<1) n=1;
    short* samples=malloc(sizeof(short)*(size_t)n);
    long long fade=n<882?n/2:441;
    for(long long i=0;i<n;i++){
        double env=1.0;
        if(fade>0&&i<fade) env=(double)i/fade;
        else if(fade>0&&i>=n-fade) env=(double)(n-1-i)/fade;
        double s=sin(2.0*3.141592653589793*freq*(double)i/44100.0);
        long v=lround(0.8*32767.0*env*s);
        if(v>32767)v=32767;
        if(v<-32768)v=-32768;
        samples[i]=(short)v; }
    Value r=aud_play_s16(line,samples,n,1,44100);
    free(samples);
    return r;
}

#endif
