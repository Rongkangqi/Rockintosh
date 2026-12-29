// SPDX-License-Identifier: MIT
// Only the explicitly selected fullscreen Wayland surface can forward keys.
// No global input grab, clipboard, key content logs, keymap access or replay.
static struct wl_keyboard *keys;
static struct wl_pointer *mouse;
static int mouse_focus, mx, my;
enum { MOUSE_CONTACT=-1, LEFT_BUTTON=0x110 };
static int focus_mode, scripted, key_focus;
static unsigned key_acks;
static unsigned char held[128];
static const char *const codes[128]={
    [1]="esc","1","2","3","4","5","6","7","8","9","0","minus","equal","backspace","tab",
    [16]="q","w","e","r","t","y","u","i","o","p","bracket_left","bracket_right","ret","ctrl",
    [30]="a","s","d","f","g","h","j","k","l","semicolon","apostrophe","grave_accent","shift",
    [43]="backslash","z","x","c","v","b","n","m","comma","dot","slash","shift_r",
    [55]="kp_multiply","alt","spc","caps_lock","f1","f2","f3","f4","f5","f6","f7","f8","f9","f10",
    [69]="num_lock","scroll_lock","kp_7","kp_8","kp_9","kp_subtract","kp_4","kp_5","kp_6",
    [78]="kp_add","kp_1","kp_2","kp_3","kp_0","kp_decimal",
    [87]="f11","f12",[96]="kp_enter","ctrl_r","kp_divide",[100]="alt_r",
    [102]="home","up","pgup","left","right","end","down","pgdn","insert","delete",
    [125]="meta_l","meta_r","compose"
};

static void change_key(uint32_t code,int pressed) {
    if (code>=128 || !codes[code] || held[code]==pressed) return;
    if (pressed && (!enabled || !key_focus || done)) return;
    char body[256];
    int len=snprintf(body,sizeof body,
        "\"execute\":\"input-send-event\",\"arguments\":{\"events\":[{\"type\":\"key\","
        "\"data\":{\"down\":%s,\"key\":{\"type\":\"qcode\",\"data\":\"%s\"}}}]}",
        pressed?"true":"false",codes[code]);
    check(len>0 && len<(int)sizeof body && exchange(body),"key delivery");
    held[code]=pressed;
    ++key_acks;
}

static void stop_keys(void) {
    key_focus=0;
    for (unsigned i=0;i<128;i++) if (held[i]) change_key(i,0);
}
static void keymap(void *d,struct wl_keyboard *k,uint32_t fmt,int32_t fd,uint32_t n) {
    close(fd);
}
static void key_enter(void *d,struct wl_keyboard *k,uint32_t sn,struct wl_surface *s,struct wl_array *a) {
    stop_keys();
    key_focus=surface && s==surface;
}
static void key_leave(void *d,struct wl_keyboard *k,uint32_t sn,struct wl_surface *s) {
    stop_keys();
}
static void key_event(void *d,struct wl_keyboard *k,uint32_t sn,uint32_t time,uint32_t code,uint32_t state) {
#ifdef A1_KEYS
    // Only in the explicitly launched A1 panel session. No global input grab.
    if (code==158) code=88;
    else if (code==139) code=28;
    else if (code==114) code=108;
    else if (code==115) code=103;
#endif
#ifdef A1_LOCAL
    // Reserve F12 on this surface even while the guest is starting.
    if (focus_mode && key_focus && code==88) {
        if (state==WL_KEYBOARD_KEY_STATE_PRESSED) done=1;
        return;
    }
#endif
    if (!key_focus || !enabled || (state!=WL_KEYBOARD_KEY_STATE_PRESSED &&
                                  state!=WL_KEYBOARD_KEY_STATE_RELEASED)) return;
    change_key(code,state==WL_KEYBOARD_KEY_STATE_PRESSED);
}
static void mods(void *d,struct wl_keyboard *k,uint32_t sn,uint32_t dep,uint32_t lock,
                 uint32_t latched,uint32_t group) {}
static void repeat(void *d,struct wl_keyboard *k,int32_t rate,int32_t delay) {}
static const struct wl_keyboard_listener keyboard_cb={
    .keymap=keymap,.enter=key_enter,.leave=key_leave,.key=key_event,
    .modifiers=mods,.repeat_info=repeat
};

static void leave_mouse(void) {
    mouse_focus=0;
    if (drag && finger==MOUSE_CONTACT) end_drag();
}
static void mouse_enter(void *d,struct wl_pointer *p,uint32_t sn,struct wl_surface *s,wl_fixed_t x,wl_fixed_t y) {
    leave_mouse();
    mouse_focus=surface && s==surface;
    mx=wl_fixed_to_int(x); my=wl_fixed_to_int(y);
}
static void mouse_leave(void *d,struct wl_pointer *p,uint32_t sn,struct wl_surface *s) {
    leave_mouse();
}
static void mouse_move(void *d,struct wl_pointer *p,uint32_t time,wl_fixed_t x,wl_fixed_t y) {
    mx=wl_fixed_to_int(x); my=wl_fixed_to_int(y);
    if (done || !mouse_focus || !enabled || (drag && finger!=MOUSE_CONTACT)) return;
    if (!drag && (mx<box.x || my<box.y || mx>=box.x+box.w || my>=box.y+box.h)) return;
    move_to(mx,my,-1);
}
static void mouse_button(void *d,struct wl_pointer *p,uint32_t sn,uint32_t time,uint32_t button,uint32_t state) {
    if (done || !mouse_focus || !enabled || button!=LEFT_BUTTON) return;
    if (state==WL_POINTER_BUTTON_STATE_PRESSED) begin_drag(MOUSE_CONTACT,mx,my);
    else if (state==WL_POINTER_BUTTON_STATE_RELEASED && drag && finger==MOUSE_CONTACT) end_drag();
}
static void mouse_axis(void *d,struct wl_pointer *p,uint32_t time,uint32_t axis,wl_fixed_t value) {}
static void mouse_frame(void *d,struct wl_pointer *p) {}
static void mouse_source(void *d,struct wl_pointer *p,uint32_t source) {}
static void mouse_stop(void *d,struct wl_pointer *p,uint32_t time,uint32_t axis) {}
static void mouse_discrete(void *d,struct wl_pointer *p,uint32_t axis,int32_t value) {}
static const struct wl_pointer_listener pointer_cb={
    .enter=mouse_enter,.leave=mouse_leave,.motion=mouse_move,.button=mouse_button,
    .axis=mouse_axis,.frame=mouse_frame,.axis_source=mouse_source,
    .axis_stop=mouse_stop,.axis_discrete=mouse_discrete
};

static void keyboard_caps(struct wl_seat *seat,uint32_t flags) {
    if (!focus_mode) return;
    if (flags&WL_SEAT_CAPABILITY_KEYBOARD) {
        if (!keys) {
            keys=wl_seat_get_keyboard(seat);
            check(keys && !wl_keyboard_add_listener(keys,&keyboard_cb,NULL),"keyboard");
        }
    } else if (keys) {
        stop_keys();
        wl_keyboard_release(keys); keys=NULL;
    }
    if (flags&WL_SEAT_CAPABILITY_POINTER) {
        if (!mouse) {
            mouse=wl_seat_get_pointer(seat);
            check(mouse && !wl_pointer_add_listener(mouse,&pointer_cb,NULL),"mouse");
        }
    } else if (mouse) {
        leave_mouse();
        wl_pointer_release(mouse); mouse=NULL;
    }
}

// The synthetic test does not acquire a physical keyboard. Drive the exact
// callbacks, including no focus, wrong surface, duplicate, and key-up on leave.
static int scripted_input(int step) {
#ifdef A1_KEYS
    const unsigned test_key=115;
#else
    const unsigned test_key=42;
#endif
    switch (step) {
    case 0:
        key_event(NULL,NULL,0,0,test_key,1);
        key_enter(NULL,NULL,0,NULL,NULL);
        key_event(NULL,NULL,0,0,test_key,1);
        check(!key_acks,"unfocused");
        key_enter(NULL,NULL,0,surface,NULL);
        key_event(NULL,NULL,0,0,test_key,1);
        key_event(NULL,NULL,0,0,test_key,1);
#ifdef A1_KEYS
        check(held[103] && !held[42],"board key mapping");
#endif
        check(key_acks==1,"repeat");
        break;
    case 1:
        key_leave(NULL,NULL,0,surface);
        key_event(NULL,NULL,0,0,test_key,0);
#ifdef A1_KEYS
        check(!held[103],"release board key");
#endif
        check(key_acks==2 && !held[42],"release on leave");
        break;
    case 2:
        mouse_button(NULL,NULL,0,0,LEFT_BUTTON,1);
        check(!acked,"unfocused pointer");
        mouse_enter(NULL,NULL,0,surface,wl_fixed_from_int(box.x+box.w/4),wl_fixed_from_int(box.y+box.h/4));
        mouse_button(NULL,NULL,0,0,LEFT_BUTTON,1);
        begin_drag(2,box.x+box.w/3,box.y+box.h/3);
        check(contacts==1 && finger==MOUSE_CONTACT,"one contact");
        break;
    case 3:
        mouse_move(NULL,NULL,0,wl_fixed_from_int(box.x+box.w*3/4),wl_fixed_from_int(box.y+box.h*3/4));
        break;
    case 4:
        mouse_leave(NULL,NULL,0,surface);
        mouse_button(NULL,NULL,0,0,LEFT_BUTTON,0);
        check(!drag && acked==3,"release on leave");
        break;
    case 7:
        return 1;
    }
    return 0;
}
