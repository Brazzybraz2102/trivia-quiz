#include "dispenser_logic.h"

Profile Dispenser::profileFor(uint8_t speed) {
    switch (speed) {
        case SPEED_SLOW: return Profile{3, 15, 1, 8};
        case SPEED_MINI: return Profile{3, 15, 3, 8};
        default:         return Profile{6, 10, 1, 10};
    }
}

Dispenser::Dispenser(uint8_t tubeCount, const uint8_t* speeds)
    : count_(tubeCount > MAX_TUBES ? MAX_TUBES : tubeCount),
      active_(-1), phase_(IDLE), profile_(profileFor(SPEED_NORMAL)),
      target_(FILL_DEG), wigglesLeft_(0), nextStepAt_(0), until_(0) {
    for (uint8_t t = 0; t < MAX_TUBES; t++) {
        speeds_[t] = t < count_ ? speeds[t] : (uint8_t)SPEED_NORMAL;
        angles_[t] = FILL_DEG;
        dispensed_[t] = 0;
        buttons_[t] = Button{false, false, false, 0};
    }
}

void Dispenser::begin(const bool* down, uint32_t now) {
    for (uint8_t t = 0; t < count_; t++) {
        // A button held at power-up must be released before it can count.
        buttons_[t] = Button{down[t], down[t], !down[t], now};
        angles_[t] = FILL_DEG;
    }
    active_ = -1;
    phase_ = IDLE;
}

void Dispenser::update(const bool* down, uint32_t now) {
    for (uint8_t t = 0; t < count_; t++) {
        Button& b = buttons_[t];
        if (down[t] != b.raw) {
            b.raw = down[t];
            b.lastChange = now;
        }
        if (b.raw == b.stable || now - b.lastChange < DEBOUNCE_MS) continue;
        b.stable = b.raw;
        if (!b.stable) {
            b.armed = true;
        } else if (b.armed) {
            b.armed = false;
            if (phase_ == IDLE) start(t, now);  // presses while busy are ignored
        }
    }
    if (phase_ != IDLE) step(now);
}

void Dispenser::start(uint8_t tube, uint32_t now) {
    active_ = tube;
    profile_ = profileFor(speeds_[tube]);
    wigglesLeft_ = profile_.wiggles;
    if (wigglesLeft_ > 0) {
        phase_ = WIGGLE_UP;
        target_ = profile_.wiggleDeg;
    } else {
        phase_ = TO_DROP;
        target_ = DROP_DEG;
    }
    nextStepAt_ = now;
}

void Dispenser::step(uint32_t now) {
    if (phase_ == HOLD || phase_ == LOCKOUT) {
        if ((int32_t)(now - until_) < 0) return;
        if (phase_ == LOCKOUT) {
            phase_ = IDLE;
            active_ = -1;
            return;
        }
        phase_ = TO_FILL;
        target_ = FILL_DEG;
        nextStepAt_ = now;
    }
    if ((int32_t)(now - nextStepAt_) < 0) return;
    nextStepAt_ = now + profile_.stepMs;
    uint8_t& a = angles_[active_];
    if (a < target_) a = (target_ - a > profile_.degPerStep) ? a + profile_.degPerStep : target_;
    else if (a > target_) a = (a - target_ > profile_.degPerStep) ? a - profile_.degPerStep : target_;
    if (a == target_) arrived(now);
}

void Dispenser::arrived(uint32_t now) {
    switch (phase_) {
        case WIGGLE_UP:
            phase_ = WIGGLE_DOWN;
            target_ = FILL_DEG;
            break;
        case WIGGLE_DOWN:
            if (--wigglesLeft_ > 0) {
                phase_ = WIGGLE_UP;
                target_ = profile_.wiggleDeg;
            } else {
                phase_ = TO_DROP;
                target_ = DROP_DEG;
            }
            break;
        case TO_DROP:
            dispensed_[active_]++;
            phase_ = HOLD;
            until_ = now + HOLD_MS;
            break;
        case TO_FILL:
            phase_ = LOCKOUT;
            until_ = now + LOCKOUT_MS;
            break;
        default:
            break;
    }
}

int8_t Dispenser::activeTube() const { return active_; }
bool Dispenser::busy() const { return phase_ != IDLE; }
uint8_t Dispenser::tubeCount() const { return count_; }
uint8_t Dispenser::angle(uint8_t t) const { return t < MAX_TUBES ? angles_[t] : 0; }
uint16_t Dispenser::dispensedCount(uint8_t t) const { return t < MAX_TUBES ? dispensed_[t] : 0; }
