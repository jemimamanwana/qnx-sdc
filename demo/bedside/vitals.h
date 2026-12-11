// SPDX-FileCopyrightText: 2026 Jemima Manwana
// SPDX-License-Identifier: GPL-3.0-or-later
// Shared message layout between the RT core (server) and the SDC gateway (client).
// Research and demo use only. Not for clinical use.
//
// The gateway does name_open(VITALS_NAME) and then MsgSend(VitalsRequest) -> VitalsSnapshot.
// The core only ever MsgReply()s, so a stuck or dead gateway can never block it.
// demo/bedside/gateway.py mirrors this struct with ctypes: keep both in step.
#pragma once
#include <cstdint>

#define VITALS_NAME "qnxsdc-vitals"
#define VITALS_MSG_GET 0x5d01   // above _IO_MAX, so it can't clash with resource-manager messages
#define VITALS_VERSION 1

struct VitalsRequest {
    uint16_t type;     // VITALS_MSG_GET
    uint16_t subtype;  // 0
};

struct VitalsSnapshot {
    uint64_t t_ms;         // CLOCK_REALTIME of this sample, ms
    uint64_t nibp_t_ms;    // time of the last NIBP measurement, ms (0 = none yet)
    uint64_t alarm_t_ms;   // when the current alarm state began, ms
    uint32_t version;      // VITALS_VERSION
    uint32_t seq;          // sample counter
    float hr, spo2, nibp_sys, nibp_dia, nibp_map;
    uint32_t alarm_on;     // tachycardia alarm latched on by the core
    char alarm_text[64];
};
static_assert(sizeof(VitalsSnapshot) == 120, "keep in step with gateway.py");
