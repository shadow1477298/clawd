// Clawd's hands: one virtual mouse and one virtual keyboard, kept open. That is fast, and apps
// keep their selection and focus (they lose both when a keyboard disappears).
// Reads lines on stdin, answers "ok" to each:
//   move X Y W H    go to X,Y on a W x H screen
//   down B | up B   B = left, right or middle
//   scroll DX DY    wheel notches
//   key NAMES       a key with held keys before it: "ctrl shift t", "Return"
//   text WORDS      type this line ("bad" when a letter is not on a US keyboard; nothing is typed then)
#define _GNU_SOURCE
#include <linux/input-event-codes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon.h>
#include "keyboard.h"
#include "pointer.h"

static struct zwlr_virtual_pointer_manager_v1 *manager;
static struct zwp_virtual_keyboard_manager_v1 *keyboards;
static struct wl_seat *seat;
static struct wl_display *display;
static struct zwp_virtual_keyboard_v1 *board;
static struct xkb_keymap *map;

static void found(void *d, struct wl_registry *r, uint32_t name, const char *type, uint32_t v) {
    (void)d; (void)v;
    if (!strcmp(type, zwlr_virtual_pointer_manager_v1_interface.name))
        manager = wl_registry_bind(r, name, &zwlr_virtual_pointer_manager_v1_interface, 1);
    else if (!strcmp(type, zwp_virtual_keyboard_manager_v1_interface.name))
        keyboards = wl_registry_bind(r, name, &zwp_virtual_keyboard_manager_v1_interface, 1);
    else if (!strcmp(type, wl_seat_interface.name) && !seat)
        seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
}
static void gone(void *d, struct wl_registry *r, uint32_t n) { (void)d; (void)r; (void)n; }
static const struct wl_registry_listener listener = { found, gone };

static uint32_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static void rest(int ms) {
    struct timespec t = { 0, ms * 1000000L };
    wl_display_roundtrip(display);
    nanosleep(&t, NULL);
}

static int open_keyboard(void) {
    struct xkb_context *context = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
    struct xkb_rule_names us = { .layout = "us" };
    if (!context || !keyboards) return 0;
    map = xkb_keymap_new_from_names(context, &us, XKB_KEYMAP_COMPILE_NO_FLAGS);
    char *text = map ? xkb_keymap_get_as_string(map, XKB_KEYMAP_FORMAT_TEXT_V1) : NULL;
    if (!text) return 0;
    size_t size = strlen(text) + 1;
    int fd = memfd_create("keymap", MFD_CLOEXEC);
    if (fd < 0 || write(fd, text, size) != (ssize_t)size) return 0;
    board = zwp_virtual_keyboard_manager_v1_create_virtual_keyboard(keyboards, seat);
    zwp_virtual_keyboard_v1_keymap(board, WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1, fd, size);
    wl_display_roundtrip(display);
    close(fd);
    free(text);
    return 1;
}

// Which key, and with Shift or not, gives this symbol?
static int locate(xkb_keysym_t want, xkb_keycode_t *code, int *shift) {
    const xkb_keysym_t *syms;
    for (int level = 0; level < 2; level++)
        for (xkb_keycode_t k = xkb_keymap_min_keycode(map); k <= xkb_keymap_max_keycode(map); k++)
            if (xkb_keymap_key_get_syms_by_level(map, k, 0, level, &syms) == 1 && syms[0] == want) {
                *code = k; *shift = level;
                return 1;
            }
    return 0;
}

static xkb_mod_mask_t mod(const char *name) { return 1u << xkb_keymap_mod_get_index(map, name); }

static void tap(xkb_keycode_t code, xkb_mod_mask_t held) {
    zwp_virtual_keyboard_v1_modifiers(board, held, 0, 0, 0);
    zwp_virtual_keyboard_v1_key(board, now(), code - 8, WL_KEYBOARD_KEY_STATE_PRESSED);
    zwp_virtual_keyboard_v1_key(board, now(), code - 8, WL_KEYBOARD_KEY_STATE_RELEASED);
    zwp_virtual_keyboard_v1_modifiers(board, 0, 0, 0, 0);
}

static int press(char *names) {
    xkb_mod_mask_t held = 0;
    xkb_keycode_t code;
    int shift;
    for (char *n = strtok(names, " "); n; n = strtok(NULL, " ")) {
        if (!strcmp(n, "ctrl")) held |= mod(XKB_MOD_NAME_CTRL);
        else if (!strcmp(n, "shift")) held |= mod(XKB_MOD_NAME_SHIFT);
        else if (!strcmp(n, "alt")) held |= mod(XKB_MOD_NAME_ALT);
        else if (!strcmp(n, "super")) held |= mod(XKB_MOD_NAME_LOGO);
        else {
            xkb_keysym_t sym = xkb_keysym_from_name(n, XKB_KEYSYM_CASE_INSENSITIVE);
            if (sym == XKB_KEY_NoSymbol || !locate(sym, &code, &shift)) return 0;
            tap(code, held | (shift ? mod(XKB_MOD_NAME_SHIFT) : 0));
            rest(30);
            return 1;
        }
    }
    return 0;
}

static int type_text(const char *text) {
    xkb_keycode_t code;
    int shift;
    for (const char *c = text; *c; c++)
        if ((unsigned char)*c > 126 || !locate(xkb_utf32_to_keysym((unsigned char)*c), &code, &shift)) return 0;
    for (const char *c = text; *c; c++) {
        locate(xkb_utf32_to_keysym((unsigned char)*c), &code, &shift);
        tap(code, shift ? mod(XKB_MOD_NAME_SHIFT) : 0);
        rest(2);
    }
    rest(20);
    return 1;
}

int main(void) {
    display = wl_display_connect(NULL);
    if (!display) return 1;
    wl_registry_add_listener(wl_display_get_registry(display), &listener, NULL);
    wl_display_roundtrip(display);
    if (!manager) return 1;
    struct zwlr_virtual_pointer_v1 *p = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(manager, seat);
    int typing = open_keyboard();
    static char line[65536];
    char name[16];
    while (fgets(line, sizeof line, stdin)) {
        line[strcspn(line, "\n")] = 0;
        unsigned x, y, w, h;
        double dx, dy;
        int good = 1;
        if (sscanf(line, "move %u %u %u %u", &x, &y, &w, &h) == 4)
            zwlr_virtual_pointer_v1_motion_absolute(p, now(), x, y, w, h);
        else if (sscanf(line, "down %15s", name) == 1 || sscanf(line, "up %15s", name) == 1)
            zwlr_virtual_pointer_v1_button(p, now(),
                !strcmp(name, "right") ? BTN_RIGHT : !strcmp(name, "middle") ? BTN_MIDDLE : BTN_LEFT,
                line[0] == 'd' ? WL_POINTER_BUTTON_STATE_PRESSED : WL_POINTER_BUTTON_STATE_RELEASED);
        else if (sscanf(line, "scroll %lf %lf", &dx, &dy) == 2) {
            zwlr_virtual_pointer_v1_axis_source(p, WL_POINTER_AXIS_SOURCE_WHEEL);
            if (dy) zwlr_virtual_pointer_v1_axis_discrete(p, now(), WL_POINTER_AXIS_VERTICAL_SCROLL,
                                                          wl_fixed_from_double(dy * 15), (int)dy);
            if (dx) zwlr_virtual_pointer_v1_axis_discrete(p, now(), WL_POINTER_AXIS_HORIZONTAL_SCROLL,
                                                          wl_fixed_from_double(dx * 15), (int)dx);
        } else if (!strncmp(line, "key ", 4)) good = typing && press(line + 4);
        else if (!strncmp(line, "text ", 5)) good = typing && type_text(line + 5);
        else good = 0;
        zwlr_virtual_pointer_v1_frame(p);
        if (wl_display_roundtrip(display) < 0) return 1;
        puts(good ? "ok" : "bad");
        fflush(stdout);
    }
    return 0;
}
