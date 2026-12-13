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
// - The loop runs SCHED_FIFO (unless --no-rt).
// - Sender check: each message's sender is looked up with ConnectClientInfo(); only the gateway's
//   user (--gateway-uid, default: rtcore's own uid) is served, anyone else gets EPERM. Under SLM both
//   run as qnxuser, so this keeps OTHER users out; it can't tell two qnxuser processes apart.
// - A resource manager, on its own normal-priority thread, serves two read-only files (0444):
//   /dev/bedside/vitals ("HR=.. SpO2=.. NIBP=../..") and /dev/bedside/alarm ("ACTIVE" or "OK").
//   The RT loop publishes into one lock-free atomic, so a reader can never make it wait.
//   Attaching a pathname needs the "pathspace" ability (SLM gives it: qnxsdc.slm.xml); rtcore drops
//   it once attached. Without it, rtcore runs on without the files.
// - Per the QNX licence, this program logs events only, never OS timer or IPC timing.
//
//   rtcore [--no-rt] [--prio 30] [--cycle 120] [--tachy-at 30] [--tachy-for 40] [--seconds 0]
//          [--period-us 100000] [--gateway-uid N]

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
#include <sys/iofunc.h>
#include <sys/iomsg.h>
#include <sys/procmgr.h>
#include <sys/stat.h>
#include <sys/neutrino.h>
#include <sys/slog2.h>
#include <sys/syspage.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>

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
    long gateway_uid = -1;  // -1: rtcore's own uid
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
        else if (!strcmp(argv[i], "--gateway-uid")) o.gateway_uid = long(next());
        else { fprintf(stderr, "usage: rtcore [--no-rt] [--prio N] [--cycle S] [--tachy-at S] [--tachy-for S] [--seconds S] [--period-us N] [--gateway-uid N]\n"); exit(2); }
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

// --- /dev/bedside resource manager -------------------------------------------------------------
// What the RT loop publishes: HR, SpO2, NIBP sys/dia and the alarm bit, packed into one 64-bit word.
std::atomic<uint64_t> g_pub{0};
static_assert(std::atomic<uint64_t>::is_always_lock_free, "the RT loop must never block on a reader");

uint64_t pack(int hr, int spo2, int sys, int dia, bool alarm) {
    auto u16 = [](int v) { return uint64_t(std::clamp(v, 0, 0xffff)); };
    return u16(hr) | u16(spo2) << 16 | u16(sys) << 32 | (u16(dia) & 0x7fff) << 48 | uint64_t(alarm) << 63;
}

iofunc_attr_t g_vitals_attr, g_alarm_attr;

// Our open control block: a snapshot of the file's text, taken at open, so one cat reads one sample.
struct BedsideOcb {
    iofunc_ocb_t hdr;  // must be first
    char text[64];
    int len;
};

iofunc_ocb_t *ocb_calloc(resmgr_context_t *, iofunc_attr_t *attr) {
    auto *ocb = static_cast<BedsideOcb *>(calloc(1, sizeof(BedsideOcb)));
    if (!ocb) return nullptr;
    uint64_t p = g_pub.load(std::memory_order_acquire);
    int hr = int(p & 0xffff), spo2 = int(p >> 16 & 0xffff), sys = int(p >> 32 & 0xffff), dia = int(p >> 48 & 0x7fff);
    if (attr == &g_alarm_attr)
        ocb->len = snprintf(ocb->text, sizeof ocb->text, "%s\n", p >> 63 ? "ACTIVE" : "OK");
    else if (sys > 0)
        ocb->len = snprintf(ocb->text, sizeof ocb->text, "HR=%d SpO2=%d NIBP=%d/%d\n", hr, spo2, sys, dia);
    else
        ocb->len = snprintf(ocb->text, sizeof ocb->text, "HR=%d SpO2=%d NIBP=--/--\n", hr, spo2);
    return &ocb->hdr;
}

void ocb_free(iofunc_ocb_t *ocb) { free(ocb); }

int io_read(resmgr_context_t *ctp, io_read_t *msg, void *vocb) {
    auto *ocb = static_cast<BedsideOcb *>(vocb);
    int st = iofunc_read_verify(ctp, msg, &ocb->hdr, nullptr);
    if (st != EOK) return st;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) return ENOSYS;
    off_t off = ocb->hdr.offset;
    size_t n = off < ocb->len ? std::min<size_t>(size_t(ocb->len - off), _IO_READ_GET_NBYTES(msg)) : 0;
    MsgReply(ctp->rcvid, ssize_t(n), ocb->text + off, n);
    ocb->hdr.offset += off_t(n);
    return _RESMGR_NOREPLY;
}

int io_write(resmgr_context_t *, io_write_t *, void *) { return EROFS; }

dispatch_t *g_dpp;
iofunc_funcs_t g_ocb_funcs{};
iofunc_mount_t g_mount;
resmgr_connect_funcs_t g_connect_funcs;
resmgr_io_funcs_t g_io_funcs;

void *bedside_thread(void *) {
    dispatch_context_t *ctp = dispatch_context_alloc(g_dpp);
    for (;;)
        if (dispatch_block(ctp)) dispatch_handler(ctp);
    return nullptr;
}

// Attach /dev/bedside/{vitals,alarm} and serve them on a SCHED_OTHER thread at priority 10.
// Returns false (and rtcore carries on without them) if the pathname can't be attached.
bool start_bedside_resmgr() {
    g_dpp = dispatch_create();
    if (!g_dpp) return false;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &g_connect_funcs, _RESMGR_IO_NFUNCS, &g_io_funcs);
    g_io_funcs.read = io_read;
    g_io_funcs.write = io_write;
    g_ocb_funcs.nfuncs = _IOFUNC_NFUNCS;
    g_ocb_funcs.ocb_calloc = ocb_calloc;
    g_ocb_funcs.ocb_free = ocb_free;
    g_mount.funcs = &g_ocb_funcs;
    for (iofunc_attr_t *a : {&g_vitals_attr, &g_alarm_attr}) {
        iofunc_attr_init(a, S_IFREG | 0444, nullptr, nullptr);
        a->uid = getuid();
        a->gid = getgid();
        a->mount = &g_mount;
    }
    if (resmgr_attach(g_dpp, nullptr, "/dev/bedside/vitals", _FTYPE_ANY, 0, &g_connect_funcs, &g_io_funcs, &g_vitals_attr) == -1 ||
        resmgr_attach(g_dpp, nullptr, "/dev/bedside/alarm", _FTYPE_ANY, 0, &g_connect_funcs, &g_io_funcs, &g_alarm_attr) == -1)
        return false;
    pthread_attr_t ta;
    pthread_attr_init(&ta);
    pthread_attr_setinheritsched(&ta, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&ta, SCHED_OTHER);
    sched_param sp{};
    sp.sched_priority = 10;
    pthread_attr_setschedparam(&ta, &sp);
    pthread_t th;
    return pthread_create(&th, &ta, bedside_thread, nullptr) == 0;
}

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

    // /dev/bedside first, then the gateway's name: SLM waits for the name, so both exist by then.
    Patient pt;
    g_pub.store(pack(int(std::lround(pt.hr)), int(std::lround(pt.spo2)), 0, 0, false), std::memory_order_release);
    bool bedside = start_bedside_resmgr();
    int bedside_err = errno;

    name_attach_t *att = name_attach(nullptr, VITALS_NAME, 0);
    if (!att) { logf(SLOG2_ERROR, "FATAL name_attach(%s): %s", VITALS_NAME, strerror(errno)); return 1; }
    // Least privilege: nothing else to attach, so give up the pathspace ability for good.
    procmgr_ability(0, PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK | PROCMGR_AID_PATHSPACE, PROCMGR_AID_EOL);
    if (bedside) logf(SLOG2_INFO, "RESMGR /dev/bedside/vitals /dev/bedside/alarm (read-only, 0444)");
    else logf(SLOG2_WARNING, "WARN no /dev/bedside: %s (needs the pathspace ability; continuing)", strerror(bedside_err));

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

    const uid_t gw_uid = opt.gateway_uid >= 0 ? uid_t(opt.gateway_uid) : getuid();
    logf(SLOG2_INFO, "UP name=%s policy=%s prio=%d period=%ldus cycle=%gs tachy=[%g,%g)s pid=%d gateway_uid=%d",
         VITALS_NAME, policy == SCHED_FIFO ? "FIFO" : "OTHER", cur.sched_priority, opt.period_us, opt.cycle,
         opt.tachy_at, opt.tachy_at + opt.tachy_for, getpid(), int(gw_uid));

    const double cps = double(SYSPAGE_ENTRY(qtime)->cycles_per_sec);
    const double dt = period_ns / 1e9;
    const uint32_t per_sec = uint32_t(std::max(1L, std::lround(1.0 / dt)));
    Alarm alarm;
    VitalsSnapshot snap{};
    snap.version = VITALS_VERSION;
    uint32_t seq = 0;
    // Gateway liveness, from its requests (name_open to a local name sends no _IO_CONNECT on
    // QNX 8, so we can't count connections). "silent" = no request for 1 s.
    bool gw_polling = false;
    uint64_t last_req_cc = 0;
    unsigned refused = 0;
    pid_t last_refused_pid = 0;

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
            g_pub.store(pack(int(std::lround(pt.hr)), int(std::lround(pt.spo2)), int(pt.nibp_sys), int(pt.nibp_dia), alarm.on),
                        std::memory_order_release);  // one atomic store: never waits on /dev/bedside readers

            if (gw_polling && double(cc - last_req_cc) / cps > 1.0) {
                gw_polling = false;
                logf(SLOG2_WARNING, "GATEWAY SILENT (no request for 1.0 s); local alarm unaffected");
            }
            if (seq % per_sec == 0) {  // once a second
                const char *gw = gw_polling ? "polling" : "silent";
                if (alarm.on) logf(SLOG2_CRITICAL, "ALARM ACTIVE %s (gateway %s)", alarm.text, gw);
                else logf(SLOG2_INFO, "tick hr=%d spo2=%d gateway=%s", int(std::lround(pt.hr)), int(std::lround(pt.spo2)), gw);
            }
            if (opt.seconds > 0 && t >= opt.seconds) break;
            continue;
        }

        // Sender check: only the gateway's user may talk to the core; anyone else gets EPERM.
        _client_info ci{};
        bool known = ConnectClientInfo(info.scoid, &ci, 0) != -1;
        if (!known || ci.cred.euid != gw_uid) {
            ++refused;
            if (info.pid != last_refused_pid) {  // one line per offending process, not per message
                logf(SLOG2_WARNING, "REFUSED pid=%d uid=%d: only uid %d may talk to the core (refused %u)",
                     info.pid, known ? int(ci.cred.euid) : -1, int(gw_uid), refused);
                last_refused_pid = info.pid;
            }
            MsgError(rcvid, EPERM);
            continue;
        }

        // Messages. name_open() sends an _IO_CONNECT first; accept it.
        if (msg.type == _IO_CONNECT) {
            MsgReply(rcvid, EOK, nullptr, 0);
        } else if (msg.type == VITALS_MSG_GET) {
            MsgReply(rcvid, EOK, &snap, sizeof snap);  // never blocks on the client
            uint64_t cc = ClockCycles();
            if (!gw_polling) {
                if (last_req_cc) logf(SLOG2_INFO, "GATEWAY POLLING again pid=%d", info.pid);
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

    logf(SLOG2_INFO, "DOWN samples=%u", seq);
    timer_delete(tid);
    name_detach(att, 0);
    return 0;
}
