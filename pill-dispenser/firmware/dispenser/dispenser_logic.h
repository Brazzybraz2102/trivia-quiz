// Dispenser logic: buttons in, servo angles out. Plain C++11 so it can be
// tested on a computer (see firmware/test). The sketch only wires it to pins.
#pragma once
#include <stdint.h>

enum Speed : uint8_t { SPEED_NORMAL, SPEED_SLOW, SPEED_MINI };

struct Profile {
    uint8_t degPerStep;
    uint16_t stepMs;
    uint8_t wiggles;
    uint8_t wiggleDeg;
};

class Dispenser {
public:
    static const uint8_t MAX_TUBES = 6;
    Dispenser(uint8_t tubeCount, const uint8_t* speeds);
    void begin(const bool* buttonsDown, uint32_t nowMs);
    void update(const bool* buttonsDown, uint32_t nowMs);
    int8_t activeTube() const;
    bool busy() const;
    uint8_t tubeCount() const;
    uint8_t angle(uint8_t tube) const;
    uint16_t dispensedCount(uint8_t tube) const;

    static const uint16_t DEBOUNCE_MS = 30;
    static const uint16_t HOLD_MS = 400;
    static const uint16_t LOCKOUT_MS = 1000;
    static const uint8_t FILL_DEG = 0;
    static const uint8_t DROP_DEG = 180;
    static Profile profileFor(uint8_t speed);

private:
    enum Phase : uint8_t { IDLE, WIGGLE_UP, WIGGLE_DOWN, TO_DROP, HOLD, TO_FILL, LOCKOUT };
    struct Button {
        bool raw;
        bool stable;
        bool armed;  // must be seen released before a press counts
        uint32_t lastChange;
    };
    void start(uint8_t tube, uint32_t nowMs);
    void step(uint32_t nowMs);
    void arrived(uint32_t nowMs);

    uint8_t count_;
    uint8_t speeds_[MAX_TUBES];
    uint8_t angles_[MAX_TUBES];
    uint16_t dispensed_[MAX_TUBES];
    Button buttons_[MAX_TUBES];
    int8_t active_;
    Phase phase_;
    Profile profile_;
    uint8_t target_;
    uint8_t wigglesLeft_;
    uint32_t nextStepAt_;
    uint32_t until_;
};
