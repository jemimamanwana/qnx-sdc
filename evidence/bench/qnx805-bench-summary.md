# Benchmark summary (QNX 8.0.5 on QEMU/KVM in WSL2, nested virtualization: not real hardware)

qnx-bench 2026-12-11T16:53:20Z on QNX 8.0.0 qnx-base-8.0.5-r1 cpus=4

## B1: timer jitter, 1 kHz periodic timer pulse (|interval - 1000 us|, microseconds)

| load | scheduling | mean | p50 | p99 | p99.9 | max | >100 us | >1 ms | n |
|---|---|---|---|---|---|---|---|---|---|
| idle | FIFO prio 30 | 136.4 | 80.1 | 932.4 | 1519.6 | 9167.2 | 12754 | 207 | 30000 |
| idle | OTHER prio 10 | 111.0 | 68.1 | 738.6 | 1210.9 | 14566.7 | 11165 | 79 | 30000 |
| loaded | FIFO prio 30 | 85.4 | 37.1 | 845.0 | 1982.6 | 12718.4 | 6223 | 174 | 30000 |
| loaded | OTHER prio 10 | 965.1 | 984.6 | 3114.6 | 4027.6 | 5076.2 | 25210 | 6016 | 30000 |

## B2: alarm path latency (milliseconds; median / p95 / max; all on the QNX clock)

| load | rtcore alarm → SDC consumer received: median | p95 | max | alarm changes |
|---|---|---|---|---|
| idle | 178 | 275 | 282 | 15 |
| loaded | 249 | 325 | 332 | 14 |

The gateway polls the RT core at 4 Hz, so up to 250 ms of this is waiting for the next poll; the rest is the gateway plus the full SDC path (MDIB transaction, WS-Eventing notification over HTTP, consumer parsing). Event-driven delivery (the core pulsing the gateway) would remove the poll wait.

## B3: footprint (idle; `pidin mem`: code / data / stack of the main thread)

| process | code | data | stack (used/max) |
|---|---|---|---|
| rtcore | 2604K | 336K | 512K/512K |
| gateway | 18M | 47M | 8192K/64M |
| supervise | 7408K | 9M | 8192K/8192K |

"code" includes shared libraries mapped into the process (libc etc.).
