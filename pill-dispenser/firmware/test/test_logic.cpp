// Host tests for the dispenser logic. Run with: make test
#include <cstdio>
#include <cstring>
#include "dispenser_logic.h"

static int failures = 0;
#define CHECK(cond) do { if (!(cond)) { std::printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); failures++; } } while (0)

// A simulated machine with a millisecond clock.
struct Sim {
    uint8_t speeds[6];
    bool buttons[6];
    uint32_t now;
    Dispenser d;
    explicit Sim(uint8_t n = 4, uint8_t speed = SPEED_NORMAL, bool bootHeld0 = false)
        : now(0), d(n, fill(speeds, speed)) {
        std::memset(buttons, 0, sizeof buttons);
        buttons[0] = bootHeld0;
        d.begin(buttons, now);
    }
    static const uint8_t* fill(uint8_t* s, uint8_t v) { for (int i = 0; i < 6; i++) s[i] = v; return s; }
    void run(uint32_t ms) { for (uint32_t k = 0; k < ms; k++) { now++; d.update(buttons, now); } }
    void press(int b, uint32_t holdMs = 100) { buttons[b] = true; run(holdMs); buttons[b] = false; }
    uint32_t runUntilIdle(uint32_t maxMs = 20000) {
        uint32_t start = now;
        while (d.busy() && now - start < maxMs) run(1);
        return now - start;
    }
};

static void press_dispenses_one() {
    Sim s;
    s.buttons[0] = true;
    uint8_t maxAngle = 0;
    for (int k = 0; k < 3000; k++) { s.run(1); if (s.d.angle(0) > maxAngle) maxAngle = s.d.angle(0); }
    s.buttons[0] = false;
    s.runUntilIdle();
    CHECK(maxAngle == 180);
    CHECK(s.d.angle(0) == 0);
    CHECK(s.d.dispensedCount(0) == 1);
}

static void held_button_dispenses_once() {
    Sim s;
    s.buttons[0] = true;
    s.run(5000);
    s.buttons[0] = false;
    s.runUntilIdle();
    CHECK(s.d.dispensedCount(0) == 1);
}

static void bounce_ignored() {
    Sim s;
    for (int k = 0; k < 5; k++) { s.buttons[0] = true; s.run(2); s.buttons[0] = false; s.run(2); }
    s.buttons[0] = true;
    s.run(200);
    s.buttons[0] = false;
    s.runUntilIdle();
    CHECK(s.d.dispensedCount(0) == 1);
}

static void short_glitch_ignored() {
    Sim s;
    s.press(0, 10);  // shorter than the 30 ms debounce
    s.run(3000);
    CHECK(s.d.dispensedCount(0) == 0);
}

static void simultaneous_press_ignored() {
    Sim s;
    s.buttons[0] = true; s.buttons[1] = true;
    s.run(100);
    CHECK(s.d.activeTube() == 0);
    s.buttons[0] = false; s.buttons[1] = false;
    s.runUntilIdle();
    s.run(2000);
    CHECK(s.d.dispensedCount(0) == 1);
    CHECK(s.d.dispensedCount(1) == 0);
}

static void press_while_moving_ignored() {
    Sim s;
    s.press(0);
    CHECK(s.d.busy());
    s.press(2);  // tube 0 still moving
    s.runUntilIdle();
    s.run(2000);
    CHECK(s.d.dispensedCount(2) == 0);
    CHECK(s.d.angle(2) == 0);
}

static void press_during_lockout_ignored() {
    Sim s;
    s.press(0);
    // wait until the disc is back at fill
    while (!(s.d.dispensedCount(0) == 1 && s.d.angle(0) == 0)) s.run(1);
    s.run(400);
    s.press(0, 100);  // 500 ms after return: still locked out
    s.runUntilIdle();
    CHECK(s.d.dispensedCount(0) == 1);
    s.run(1100);
    s.press(0, 100);
    s.runUntilIdle();
    CHECK(s.d.dispensedCount(0) == 2);
}

static void boot_with_button_held_does_nothing() {
    Sim s(4, SPEED_NORMAL, true);
    for (int t = 0; t < 4; t++) CHECK(s.d.angle(t) == 0);
    s.run(3000);
    CHECK(s.d.dispensedCount(0) == 0);
    CHECK(!s.d.busy());
    s.buttons[0] = false;
    s.run(100);
    s.press(0);
    s.runUntilIdle();
    CHECK(s.d.dispensedCount(0) == 1);
}

static void count_rises_when_disc_reaches_drop() {
    Sim s;
    s.press(0, 40);
    while (s.d.angle(0) < 180 && s.d.busy()) { CHECK(s.d.dispensedCount(0) == 0); s.run(1); }
    CHECK(s.d.dispensedCount(0) == 1);
}

static void holds_at_drop_for_400ms() {
    Sim s;
    s.press(0, 40);
    while (s.d.angle(0) < 180) s.run(1);
    uint32_t start = s.now;
    while (s.d.angle(0) == 180) s.run(1);
    uint32_t held = s.now - start;
    CHECK(held >= 400 && held <= 420);
}

static uint32_t cycleTime(uint8_t speed, int* wiggles) {
    Sim s(1, speed);
    s.press(0, 40);
    uint32_t start = s.now;
    int changes = 0, dir = 0;
    uint8_t last = 0;
    while (s.d.angle(0) < 180) {
        s.run(1);
        uint8_t a = s.d.angle(0);
        int nd = a > last ? 1 : (a < last ? -1 : dir);
        if (nd == 1 && dir == -1) changes++;  // came back down and went up again
        if (nd != 0) dir = nd;
        last = a;
    }
    while (s.d.angle(0) != 0) s.run(1);
    *wiggles = changes;
    return s.now - start;
}

static void profiles_differ() {
    int wn, ws, wm;
    uint32_t tn = cycleTime(SPEED_NORMAL, &wn);
    uint32_t ts = cycleTime(SPEED_SLOW, &ws);
    uint32_t tm = cycleTime(SPEED_MINI, &wm);
    CHECK(ts > tn);
    CHECK(tm > tn);
    CHECK(wn == 1);   // NORMAL: 1 wiggle then up to 180
    CHECK(wm == 3);   // MINI: 3 wiggles then up to 180
}

static void bad_tube_count_is_clamped() {
    uint8_t speeds[8] = {0};
    Dispenser d(9, speeds);
    CHECK(d.tubeCount() == 6);
}

int main() {
    struct { const char* name; void (*fn)(); } tests[] = {
        {"press_dispenses_one", press_dispenses_one},
        {"held_button_dispenses_once", held_button_dispenses_once},
        {"bounce_ignored", bounce_ignored},
        {"short_glitch_ignored", short_glitch_ignored},
        {"simultaneous_press_ignored", simultaneous_press_ignored},
        {"press_while_moving_ignored", press_while_moving_ignored},
        {"press_during_lockout_ignored", press_during_lockout_ignored},
        {"boot_with_button_held_does_nothing", boot_with_button_held_does_nothing},
        {"count_rises_when_disc_reaches_drop", count_rises_when_disc_reaches_drop},
        {"holds_at_drop_for_400ms", holds_at_drop_for_400ms},
        {"profiles_differ", profiles_differ},
        {"bad_tube_count_is_clamped", bad_tube_count_is_clamped},
    };
    for (auto& t : tests) {
        int before = failures;
        t.fn();
        std::printf("%s %s\n", failures == before ? "ok  " : "FAIL", t.name);
    }
    if (failures) { std::printf("%d check(s) failed\n", failures); return 1; }
    std::printf("all tests passed\n");
    return 0;
}
