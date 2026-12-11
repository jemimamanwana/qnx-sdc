// SPDX-FileCopyrightText: 2026 Jemima Manwana
// SPDX-License-Identifier: GPL-3.0-or-later
// qnx-sdc RT core: the bedside part that must keep working on its own.
// Research and demo use only. Not for clinical use.
//
// - A periodic timer delivers a pulse every 100 ms (--period-us) to our channel (timer_create + SIGEV_PULSE).
// - On each pulse we compute the next (simulated) vitals sample and run the tachycardia alarm:
//   HR > 120/min continuously for >= 2 s -> ALARM ON; HR <= 120 for 2 s -> ALARM OFF.
// - The local alarm is announced here, on the device (stdout + slog2), independent of the
//   network. While it is on, the core prints "ALARM ACTIVE" every second.
// - The SDC gateway is a separate process. It connects with name_open(VITALS_NAME) and asks for
//   the latest snapshot with MsgSend(). The core only MsgReply()s, so if the gateway hangs or is
//   killed (kill -9), the core never blocks and the alarm carries on.
// - The loop runs SCHED_FIFO (unless --no-rt); pulse-to-pulse jitter is measured with
//   ClockCycles() and reported every 10 s.
//
//   rtcore [--no-rt] [--prio 30] [--cycle 120] [--tachy-at 30] [--tachy-for 40] [--seconds 0]
//          [--period-us 100000] [--bench N]
//   --bench N: record N pulse-to-pulse deviations, print percentiles, exit (used by bench/).

#include <cerrno>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <pthread.h>
#include <sched.h>
#include <sys/dispatch.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>
#include <sys/slog2.h>
#include <sys/syspage.h>
#include <unistd.h>

#include <algorithm>
#include <vector>

#include "vitals.h"

namespace {

constexpr int kTimerCode = _PULSE_CODE_MINAVAIL + 1;
constexpr double kHrLimit = 120.0;
constexpr double kAlarmDelayS = 2.0;

slog2_buffer_t g_slog;
bool g_slog_ok = false;

uint64_t now_ms() {
    timespec ts{};
    clock_gettime(CLOCK_REALTIME, &ts);
    return uint64_t(ts.tv_sec) * 1000u + uint64_t(ts.tv_nsec) / 1000000u;
}

// One line to stdout with a wall-clock timestamp, and the same text to slog2.
void logf(int sev, const char *fmt, ...) {
    char msg[256];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof msg, fmt, ap);
    va_end(ap);
    uint64_t t = now_ms();
    time_t s = time_t(t / 1000);
    tm tmv{};
    gmtime_r(&s, &tmv);
    printf("%02d:%02d:%02d.%03u rtcore %s\n", tmv.tm_hour, tmv.tm_min, tmv.tm_sec, unsigned(t % 1000), msg);
    if (g_slog_ok) slog2c(g_slog, 0, uint8_t(sev), msg);
}

struct Options {
    bool rt = true;
    int prio = 30;
    double cycle = 120, tachy_at = 30, tachy_for = 40, seconds = 0;
    long period_us = 100000;
    long bench = 0;
};

Options parse(int argc, char **argv) {
    Options o;
    for (int i = 1; i < argc; ++i) {
        auto next = [&]() -> double {
            if (i + 1 >= argc) { fprintf(stderr, "missing value for %s\n", argv[i]); exit(2); }
            return atof(argv[++i]);
        };
        if (!strcmp(argv[i], "--no-rt")) o.rt = false;
        else if (!strcmp(argv[i], "--prio")) o.prio = int(next());
        else if (!strcmp(argv[i], "--cycle")) o.cycle = next();
        else if (!strcmp(argv[i], "--tachy-at")) o.tachy_at = next();
        else if (!strcmp(argv[i], "--tachy-for")) o.tachy_for = next();
        else if (!strcmp(argv[i], "--seconds")) o.seconds = next();
        else if (!strcmp(argv[i], "--period-us")) o.period_us = long(next());
        else if (!strcmp(argv[i], "--bench")) o.bench = long(next());
        else { fprintf(stderr, "usage: rtcore [--no-rt] [--prio N] [--cycle S] [--tachy-at S] [--tachy-for S] [--seconds S] [--period-us N] [--bench N]\n"); exit(2); }
    }
    return o;
}

// Simulated patient. Deterministic, so demo runs are repeatable.
struct Patient {
    double hr = 72, spo2 = 98;
    double nibp_sys = 0, nibp_dia = 0, nibp_map = 0;
    uint64_t nibp_t = 0;
    double next_nibp_s = 2;  // first cuff measurement 2 s after start

    void step(double t, double dt, const Options &o) {
        double phase = std::fmod(t, o.cycle);
        bool tachy = phase >= o.tachy_at && phase < o.tachy_at + o.tachy_for;
        double hr_target = (tachy ? 138 : 72) + 2.0 * std::sin(2 * M_PI * t / 7.0);
        hr += (hr_target - hr) * (1 - std::exp(-dt / 1.5));  // ~1.5 s time constant
        double spo2_target = (tachy ? 95.0 : 97.6) + 0.7 * std::sin(2 * M_PI * t / 23.0);
        spo2 += (spo2_target - spo2) * (1 - std::exp(-dt / 3.0));
        if (t >= next_nibp_s) {  // cuff measurement every 30 s
            nibp_sys = std::round((tachy ? 134 : 120) + 4 * std::sin(t / 31.0));
            nibp_dia = std::round((tachy ? 86 : 79) + 3 * std::sin(t / 17.0));
            nibp_map = std::round((nibp_sys + 2 * nibp_dia) / 3);
            nibp_t = now_ms();
            next_nibp_s += 30;
        }
    }
};

struct Alarm {
    bool on = false;
    double above_s = 0, below_s = 0;
    uint64_t since_ms = 0;
    char text[64] = "";

    // Returns +1 when the alarm switches on, -1 when it switches off, 0 otherwise.
    int step(double hr, double dt) {
        if (hr > kHrLimit) { above_s += dt; below_s = 0; } else { below_s += dt; above_s = 0; }
        if (!on && above_s >= kAlarmDelayS - 1e-6) {
            on = true; since_ms = now_ms();
            snprintf(text, sizeof text, "HR %d > %d for %g s", int(std::lround(hr)), int(kHrLimit), kAlarmDelayS);
            return +1;
        }
        if (on && below_s >= kAlarmDelayS - 1e-6) {
            on = false; since_ms = now_ms(); text[0] = 0;
            return -1;
        }
        if (on) snprintf(text, sizeof text, "HR %d > %d for %g s", int(std::lround(hr)), int(kHrLimit), kAlarmDelayS);
        return 0;
    }
};

union Msg {
    _pulse pulse;
    VitalsRequest req;
    uint16_t type;
    _io_connect connect;
    char raw[512];
};

}  // namespace

int main(int argc, char **argv) {
    setvbuf(stdout, nullptr, _IOLBF, 0);
    Options opt = parse(argc, argv);

    slog2_buffer_set_config_t cfg{};
    cfg.buffer_set_name = "qnxsdc-rtcore";
    cfg.num_buffers = 1;
    cfg.verbosity_level = SLOG2_INFO;
    cfg.buffer_config[0].buffer_name = "rtcore";
    cfg.buffer_config[0].num_pages = 4;
    g_slog_ok = slog2_register(&cfg, &g_slog, 0) == 0;

    if (opt.rt) {
        sched_param sp{};
        sp.sched_priority = opt.prio;
        int rc = pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);
        if (rc) logf(SLOG2_WARNING, "WARN SCHED_FIFO prio %d failed: %s (continuing)", opt.prio, strerror(rc));
    }
    int policy = 0;
    sched_param cur{};
    pthread_getschedparam(pthread_self(), &policy, &cur);

    name_attach_t *att = name_attach(nullptr, VITALS_NAME, 0);
    if (!att) { logf(SLOG2_ERROR, "FATAL name_attach(%s): %s", VITALS_NAME, strerror(errno)); return 1; }

    int self_coid = ConnectAttach(0, 0, att->chid, _NTO_SIDE_CHANNEL, 0);
    sigevent ev{};
    SIGEV_PULSE_INIT(&ev, self_coid, cur.sched_priority, kTimerCode, 0);
    timer_t tid{};
    if (timer_create(CLOCK_MONOTONIC, &ev, &tid) == -1) { logf(SLOG2_ERROR, "FATAL timer_create: %s", strerror(errno)); return 1; }
    itimerspec its{};
    const long period_ns = opt.period_us * 1000;
    its.it_value.tv_sec = its.it_interval.tv_sec = period_ns / 1000000000L;
    its.it_value.tv_nsec = its.it_interval.tv_nsec = period_ns % 1000000000L;
    timer_settime(tid, 0, &its, nullptr);

    logf(SLOG2_INFO, "UP name=%s policy=%s prio=%d period=%ldus cycle=%gs tachy=[%g,%g)s pid=%d",
         VITALS_NAME, policy == SCHED_FIFO ? "FIFO" : "OTHER", cur.sched_priority, opt.period_us, opt.cycle,
         opt.tachy_at, opt.tachy_at + opt.tachy_for, getpid());

    const double cps = double(SYSPAGE_ENTRY(qtime)->cycles_per_sec);
    const double dt = period_ns / 1e9;
    const uint32_t per_sec = uint32_t(std::max(1L, std::lround(1.0 / dt)));
    std::vector<float> devs;
    if (opt.bench > 0) devs.reserve(size_t(opt.bench));
    Patient pt;
    Alarm alarm;
    VitalsSnapshot snap{};
    snap.version = VITALS_VERSION;
    uint32_t seq = 0;
    uint64_t last_cc = 0, requests = 0;
    double max_jitter_us = 0, sum_abs_jitter_us = 0;
    unsigned jitter_n = 0;
    // Gateway liveness, from its requests (name_open to a local name sends no _IO_CONNECT on
    // QNX 8, so we can't count connections). "silent" = no request for 1 s.
    bool gw_polling = false;
    uint64_t last_req_cc = 0;

    for (;;) {
        Msg msg;
        _msg_info info;
        int rcvid = MsgReceive(att->chid, &msg, sizeof msg, &info);
        if (rcvid == -1) { logf(SLOG2_ERROR, "MsgReceive: %s", strerror(errno)); continue; }

        if (rcvid == 0) {  // pulse
            if (msg.pulse.code == _PULSE_CODE_DISCONNECT) {
                ConnectDetach(msg.pulse.scoid);
                continue;
            }
            if (msg.pulse.code != kTimerCode) continue;

            uint64_t cc = ClockCycles();
            if (last_cc) {
                double j = (double(cc - last_cc) / cps - dt) * 1e6;
                if (std::fabs(j) > max_jitter_us) max_jitter_us = std::fabs(j);
                sum_abs_jitter_us += std::fabs(j);
                ++jitter_n;
                if (opt.bench > 0) devs.push_back(float(j));
            }
            last_cc = cc;

            ++seq;
            double t = seq * dt;
            pt.step(t, dt, opt);
            int change = alarm.step(pt.hr, dt);
            if (change > 0) logf(SLOG2_CRITICAL, "ALARM ON  tachycardia: %s", alarm.text);
            if (change < 0) logf(SLOG2_NOTICE, "ALARM OFF hr=%d", int(std::lround(pt.hr)));

            snap.t_ms = now_ms();
            snap.seq = seq;
            snap.hr = float(pt.hr);
            snap.spo2 = float(pt.spo2);
            snap.nibp_sys = float(pt.nibp_sys);
            snap.nibp_dia = float(pt.nibp_dia);
            snap.nibp_map = float(pt.nibp_map);
            snap.nibp_t_ms = pt.nibp_t;
            snap.alarm_on = alarm.on;
            snap.alarm_t_ms = alarm.since_ms;
            memcpy(snap.alarm_text, alarm.text, sizeof snap.alarm_text);

            if (gw_polling && double(cc - last_req_cc) / cps > 1.0) {
                gw_polling = false;
                logf(SLOG2_WARNING, "GATEWAY SILENT (no request for 1.0 s); local alarm unaffected");
            }
            if (!opt.bench && seq % per_sec == 0) {  // once a second
                const char *gw = gw_polling ? "polling" : "silent";
                if (alarm.on) logf(SLOG2_CRITICAL, "ALARM ACTIVE %s (gateway %s)", alarm.text, gw);
                else logf(SLOG2_INFO, "tick hr=%d spo2=%d gateway=%s", int(std::lround(pt.hr)), int(std::lround(pt.spo2)), gw);
            }
            if (!opt.bench && seq % (10 * per_sec) == 0 && jitter_n) {  // every 10 s
                logf(SLOG2_INFO, "JITTER n=%u mean_abs=%.1fus max=%.1fus requests=%llu", jitter_n,
                     sum_abs_jitter_us / jitter_n, max_jitter_us, (unsigned long long)requests);
                max_jitter_us = sum_abs_jitter_us = 0;
                jitter_n = 0;
            }
            if (opt.bench > 0 && long(devs.size()) >= opt.bench) break;
            if (opt.seconds > 0 && t >= opt.seconds) break;
            continue;
        }

        // Messages. name_open() sends an _IO_CONNECT first; accept it.
        if (msg.type == _IO_CONNECT) {
            MsgReply(rcvid, EOK, nullptr, 0);
        } else if (msg.type == VITALS_MSG_GET) {
            ++requests;
            MsgReply(rcvid, EOK, &snap, sizeof snap);  // never blocks on the client
            uint64_t cc = ClockCycles();
            if (!gw_polling) {
                if (last_req_cc) logf(SLOG2_INFO, "GATEWAY POLLING again pid=%d after %.2f s", info.pid, double(cc - last_req_cc) / cps);
                else logf(SLOG2_INFO, "GATEWAY POLLING pid=%d", info.pid);
                gw_polling = true;
            }
            last_req_cc = cc;
        } else if (msg.type > _IO_BASE && msg.type <= _IO_MAX) {
            MsgError(rcvid, ENOSYS);
        } else {
            MsgError(rcvid, EINVAL);
        }
    }

    if (opt.bench > 0 && !devs.empty()) {
        // Deviation of each pulse-to-pulse interval from the period, in microseconds.
        std::vector<float> a(devs.size());
        std::transform(devs.begin(), devs.end(), a.begin(), [](float v) { return std::fabs(v); });
        std::sort(a.begin(), a.end());
        auto pct = [&](double q) { return a[std::min(a.size() - 1, size_t(q * double(a.size() - 1) + 0.5))]; };
        double sum = 0;
        for (float v : a) sum += v;
        unsigned over100 = unsigned(std::count_if(a.begin(), a.end(), [](float v) { return v > 100; }));
        unsigned over1000 = unsigned(std::count_if(a.begin(), a.end(), [](float v) { return v > 1000; }));
        printf("BENCH policy=%s prio=%d period_us=%ld n=%zu abs_dev_us: mean=%.1f p50=%.1f p99=%.1f p99.9=%.1f max=%.1f "
               ">100us=%u >1ms=%u\n", policy == SCHED_FIFO ? "FIFO" : "OTHER", cur.sched_priority, opt.period_us,
               a.size(), sum / a.size(), pct(0.5), pct(0.99), pct(0.999), a.back(), over100, over1000);
    }
    logf(SLOG2_INFO, "DOWN samples=%u", seq);
    timer_delete(tid);
    name_detach(att, 0);
    return 0;
}
