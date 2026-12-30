// SPDX-License-Identifier: MIT
// A1 host-side launcher, 480x800 at the native DSI resolution.
#include <cairo.h>
enum { MENU_W=480, MENU_H=800, STRIDE=MENU_W*4, FRAME=STRIDE*MENU_H };
enum { SELECT, PREPARE, TEST_OK, SESSION_END, SESSION_ERROR };
enum { INK=0x10302F, PALE=0xF8F3DB, MINT=0xAFF2CA, SLATE=0x1D4140,
       SOFT=0xB3CBC1, ORANGE=0xFE784A };
static void ink(cairo_t *c,int col) {
    cairo_set_source_rgb(c,((col>>16)&255)/255.,((col>>8)&255)/255.,(col&255)/255.);
}
static void label(cairo_t *c,int x,int y,int size,int color,int style,const char *s) {
    const char *face=style==1?"DejaVu Sans":style==2?"DejaVu Sans Mono":
                     style==3?"Source Han Sans CN Medium":"Source Han Sans CN";
    cairo_select_font_face(c,face,CAIRO_FONT_SLANT_NORMAL,style==1?CAIRO_FONT_WEIGHT_BOLD:CAIRO_FONT_WEIGHT_NORMAL);
    cairo_set_font_size(c,size);
    ink(c,color);
    cairo_text_extents_t ext;
    cairo_text_extents(c,s,&ext);
    if (x<0) x=(int)(MENU_W-ext.width-30-ext.x_bearing);
    check(x>=0 && x+ext.width+ext.x_bearing<=MENU_W-14,"menu text overflow");
    cairo_move_to(c,x,y);
    cairo_show_text(c,s);
}
static void path(cairo_t *c,const int *p,int n,int fill,int color) {
    ink(c,color);
    cairo_move_to(c,p[0],p[1]);
    for (int i=2;i<n;i+=2) cairo_line_to(c,p[i],p[i+1]);
    if (fill) cairo_fill(c); else cairo_stroke(c);
}
#define POLY(c,col,...) do {const int pts[]={__VA_ARGS__};path(c,pts,sizeof pts/sizeof *pts,1,col);} while (0)
static void round_box(cairo_t *c,double x,double y,double w,double h,double r,int color) {
    const double q=1.570796326795;
    ink(c,color);
    cairo_new_sub_path(c);
    cairo_arc(c,x+w-r,y+r,r,-q,0);
    cairo_arc(c,x+w-r,y+h-r,r,0,q);
    cairo_arc(c,x+r,y+h-r,r,q,2*q);
    cairo_arc(c,x+r,y+r,r,2*q,3*q);
    cairo_close_path(c);
    cairo_fill(c);
}
static void landscape(cairo_t *c) {
    ink(c,INK);
    cairo_paint(c);
    cairo_pattern_t *sky=cairo_pattern_create_linear(0,0,0,220);
    cairo_pattern_add_color_stop_rgb(sky,0,.85,.94,.85);
    cairo_pattern_add_color_stop_rgb(sky,.52,.99,.92,.73);
    cairo_pattern_add_color_stop_rgb(sky,1,.98,.75,.54);
    cairo_set_source(c,sky);
    cairo_rectangle(c,0,0,480,264);
    cairo_fill(c);
    cairo_pattern_destroy(sky);
    ink(c,ORANGE);
    cairo_arc(c,390,142,48,0,6.29);
    cairo_fill(c);
    POLY(c,0x9CBBA4,0,222,0,138,40,154,74,175,148,134,176,151,233,122,297,170,
         315,162,345,179,396,159,420,162,480,146,480,270,0,270);
    POLY(c,0x639B8E,0,250,0,164,35,174,105,201,142,192,194,161,225,178,251,169,
         287,185,321,153,333,155,370,130,428,186,480,166,480,270,0,270);
    POLY(c,0x447B73,370,130,362,149,346,172,332,178,306,205,409,209,428,186);
    POLY(c,0x366862,0,153,27,165,78,191,100,191,126,204,154,192,178,207,218,213,
         313,176,340,207,374,193,402,195,480,155,480,270,0,270);
    POLY(c,0x234D47,0,187,64,217,117,205,151,226,222,212,273,228,310,207,349,214,
         414,180,480,210,480,270,0,270);
    POLY(c,INK,0,207,39,222,61,221,121,241,163,232,224,245,272,232,324,227,
         355,216,402,224,480,187,480,276,0,276);
    for (int i=0;i<3;i++) {
        int x=321+i*21,y=i==1?85:i==2?71:78;
        cairo_set_line_width(c,1.8);
        ink(c,INK);
        cairo_move_to(c,x-7,y-2);
        cairo_rel_curve_to(c,3,0,6,2,7,4);
        cairo_rel_curve_to(c,1,-2,4,-4,7,-4);
        cairo_stroke(c);
    }
    label(c,29,42,16,INK,2,"DSHANPI A1");
    label(c,-1,42,16,INK,2,"RK3576 / 8 GiB");
    label(c,26,107,44,INK,1,"Rockintosh");
}
static void symbol(cairo_t *c,int x,int y,int k,int color) {
    cairo_save(c);
    cairo_translate(c,x,y);
    ink(c,color);
    cairo_set_line_width(c,2.5);
    cairo_set_line_join(c,CAIRO_LINE_JOIN_ROUND);
    cairo_set_line_cap(c,CAIRO_LINE_CAP_ROUND);
    if (k==0) {
        POLY(c,color,-8,-12,-8,12,11,0);
    } else if (k==1) {
        cairo_rectangle(c,-14,-10,28,20);
        cairo_stroke(c);
        for (int j=0;j<2;j++) for (int i=0;i<4;i++)
            round_box(c,-10+i*6,-6+j*5,2.3,2.3,.4,color);
        round_box(c,-6,4,12,2,1,color);
    } else {
        cairo_move_to(c,-4,-8);cairo_line_to(c,-12,0);cairo_line_to(c,-4,8);
        cairo_move_to(c,-12,0);cairo_line_to(c,4,0);
        cairo_rel_curve_to(c,8,0,8,-4,8,-11);
        cairo_stroke(c);
    }
    cairo_restore(c);
}
static int hit_row(int x,int y) {
    if (x<26 || x>=454 || y<337 || y>=637 || (y-337)%104>=92) return -1;
    return (y-337)/104;
}
#ifdef A1_CYCLE
static int auto_action=-1,seconds_left=12,manual;
#endif
static void menu_art(cairo_surface_t *s,int view,int index) {
    cairo_t *c=cairo_create(s);
    landscape(c);
#ifdef A1_CYCLE
    label(c,28,284,24,PALE,3,"板载启动菜单");
#else
    label(c,28,284,24,PALE,3,"内核启动实验");
#endif
#ifdef A1_MONTEREY_MENU
    label(c,-1,283,16,MINT,2,"12.6 / ARM64");
    label(c,29,314,16,SOFT,0,"本机载入 macOS 恢复环境，仅显示启动日志。");
    if (view==SELECT) {
        static const char *const names[]={"启动恢复环境","恢复与 USB 检测","返回 Buildroot"};
        static const char *const sub[]={"验证系统进程与屏幕   ·   约 2 分钟","另接入虚拟键盘和指针设备","退出并取消下一次自动启动"};
#else
    label(c,-1,283,16,MINT,2,"XNU / ARM64");
    label(c,29,314,16,SOFT,0,"APFS 恢复卷只读加载，尚未进入桌面。");
    if (view==SELECT) {
        static const char *const names[]={"启动 XNU","键鼠与显示自检","返回 Buildroot"};
#ifdef A1_CYCLE
        static const char *const sub[]={"竖屏交互   ·   返回键或 F12 退出","自动检查启动画面和输入   ·   约 1 分钟","退出本轮及后续的开机实验"};
#else
        static const char *const sub[]={"竖屏交互   ·   返回键或 F12 退出","自动测试竖屏与横屏   ·   约 3 分钟","关闭菜单，保留当前系统"};
#endif
#endif
        for (int i=0;i<3;i++) {
            int y=337+i*104,sel=i==index,col=sel?INK:PALE;
            round_box(c,26,y,428,92,18,sel?MINT:SLATE);
            symbol(c,61,y+46,i,sel?INK:MINT);
            label(c,94,y+39,22,col,3,names[i]);
            label(c,95,y+67,15,sel?0x28554A:SOFT,0,sub[i]);
            if (sel) POLY(c,INK,419,y+39,427,y+46,419,y+53);
        }
    } else {
#ifdef A1_MONTEREY_MENU
        static const char *const titles[]={"","正在启动恢复环境","恢复服务已运行","会话已结束","启动检测未通过"};
        static const char *const line1[]={"","正在从本机载入系统","已核对系统进程与屏幕输出","已返回板载系统","请检查本次运行记录"};
        static const char *const line2[]={"","稍后将在此显示启动日志","本次恢复测试已结束","已退出本次虚拟机","请在重试前核实临时文件状态"};
#else
#ifdef A1_CYCLE
        static const char *const titles[]={"","正在准备启动","本次自检通过","内核会话已结束","实验未完成"};
        static const char *const line1[]={"","正在校验本地启动文件","恢复卷已挂载，键鼠事件已分发","已返回板载系统","请检查本次运行记录"};
#else
        static const char *const titles[]={"","正在准备启动","双画幅自检通过","内核会话已结束","实验未完成"};
        static const char *const line1[]={"","正在校验启动文件与恢复卷","两次挂载成功，键鼠事件均已分发","本次启动的临时文件已清理","请检查本次运行记录"};
#endif
        static const char *const line2[]={"","稍后将显示客体启动日志","未观察到 macOS 用户态运行","已退出本次虚拟机","请在重试前核实临时文件状态"};
#endif
        round_box(c,26,337,428,300,18,SLATE);
        int color=view==SESSION_ERROR?ORANGE:MINT;
        ink(c,color);cairo_set_line_width(c,3);cairo_arc(c,76,395,24,0,6.29);cairo_stroke(c);
        if (view==PREPARE) symbol(c,77,395,0,color);
        else if (view==SESSION_ERROR) label(c,71,404,24,color,1,"!");
        else {cairo_move_to(c,65,395);cairo_rel_line_to(c,7,7);cairo_rel_line_to(c,14,-16);cairo_stroke(c);}
        label(c,51,477,29,PALE,3,titles[view]);
        label(c,52,522,18,SOFT,0,line1[view]);
        label(c,52,555,18,SOFT,0,line2[view]);
        label(c,52,607,16,MINT,2,"DSI-1   /   480 x 800");
    }
#ifdef A1_CYCLE
    if (view==SELECT && auto_action>=0) {
        char msg[128];
        snprintf(msg,sizeof msg,"%d 秒后%s",seconds_left,
#ifdef A1_MONTEREY_MENU
                 manual || auto_action==2?"返回 Buildroot":auto_action?"开始恢复与 USB 检测":"启动恢复环境");
#else
                 manual || auto_action==2?"返回 Buildroot":"开始键鼠与显示自检");
#endif
        label(c,29,677,17,PALE,3,msg);
        round_box(c,29,693,422,4,2,SLATE);
        round_box(c,29,693,422.0*seconds_left/(manual?45:12),4,2,MINT);
#ifdef A1_MONTEREY_MENU
    } else label(c,29,682,16,SOFT,0,"板载 eMMC   ·   单核模拟   ·   2 GiB 内存");
#else
    } else label(c,29,682,16,SOFT,0,"板载 eMMC   ·   单核模拟   ·   4 GiB 内存");
#endif
#else
    label(c,29,682,16,SOFT,0,"启动与自检会在 eMMC 创建临时文件。");
#endif
    round_box(c,29,704,422,1,0,0x3B5D55);
    label(c,29,745,18,PALE,3,view==SELECT?"音量键选择      菜单键确认      返回键退出":
          view==PREPARE?"正在启动，请勿断电":"即将返回原系统");
    label(c,29,776,15,SOFT,0,view==SELECT?"也可使用方向键、回车键和 Esc":"Rockintosh   /   DshanPi A1");
    check(cairo_status(c)==CAIRO_STATUS_SUCCESS,"rendering");
    cairo_destroy(c);
    cairo_surface_flush(s);
}
