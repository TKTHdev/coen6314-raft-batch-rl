# TKT-Raft

[English](README.md) | [日本語](README.ja.md)

## Overview
- Simple implementation of Raft Consensus Algorithm
- Written in Go
- Usable as a Go library (`package raft`) with a pluggable `StateMachine` interface

## Features
- Leader election
- Log replication
- Safety (term, commit index, etc.)
- Pluggable state machine — bring your own `Apply`/`Query` implementation
- Built-in KV store (`KVStore`) for SET / GET / DELETE workloads
- Built-in pixel canvas (`PixelGrid`) — a 64x64 colour grid drawn in the shell, making consistency visible
- Persistent storage (WAL for log, binary state file)
- Read-path optimization via quorum-read batching

---

### Directory Structure

```
raft/                  ← package raft  (library)
  raft.go              ← Config struct, New(), Raft struct
  consensus.go         ← Run(), election, replication loop
  rpc.go               ← RPC types and handlers
  handle_client.go     ← Request batching, Response type
  statemachine.go      ← StateMachine interface + KVStore
  pixel.go             ← PixelGrid state machine (64x64 canvas)
  pixel_render.go      ← Terminal rendering of the canvas
  storage.go           ← WAL / state persistence
  conns.go             ← TCP RPC listener & dialer
  config.go            ← cluster.conf parser (ParseConfig)
  logger.go            ← Debug logging
  cmd/                 ← package main  (binary)
    main.go            ← CLI entry point (urfave/cli)
    cluster.go         ← Client-side connections & leader discovery
    client.go          ← YCSB benchmark client
    paint.go           ← Pixel canvas client
```

---

### Key Modules

| File | Responsibility |
|---|---|
| `raft.go` | `Config`, `New()`, `Raft` struct |
| `consensus.go` | `Run()`, `doFollower`, `doLeader`, `startElection`, `processReadBatch` |
| `rpc.go` | `AppendEntries`, `RequestVote`, `Execute`, `Read` RPC handlers & senders |
| `handle_client.go` | `handleClientRequest` — batches writes to log, reads to quorum path |
| `statemachine.go` | `StateMachine` interface, `KVStore` implementation, `applyCommand` |
| `pixel.go` | `PixelGrid` — the 64x64 pixel canvas state machine |
| `pixel_render.go` | `RunPixelDisplay` — draws the canvas and node status in the terminal |
| `storage.go` | Binary WAL for log entries; binary state file for term/votedFor |
| `conns.go` | `listenRPC`, `dialRPCToPeer` |
| `config.go` | `ParseConfig` — reads `cluster.conf` JSON |

### StateMachine Interface

```go
type StateMachine interface {
    Apply(cmd []byte) []byte  // called after a log entry is committed
    Query(cmd []byte) []byte  // called after quorum confirmation (read path, no log)
}
```

Commands prefixed with `GET` are routed to the quorum-read path (`Query`); all others go through the Raft log (`Apply`).

---

## Pixel Canvas — Seeing Consistency in Colour

Every node holds a 64x64 colour canvas as its state and keeps drawing it in the shell. The
commands written to the Raft log are colour transition functions, so **when all nodes show the
same picture and the same hash, the state machine is consistent** — visibly so.

### Commands

| Command | Path | Meaning |
|---|---|---|
| `SET <x> <y> <RRGGBB>` | Raft log (`Apply`) | Transition pixel (x, y) to the given colour |
| `GET <x> <y>` | Quorum read (`Query`) | Current colour of the pixel, as `RRGGBB` |
| `GET HASH` | Quorum read (`Query`) | `<FNV-1a hash of the canvas> <transitions applied>` |

Coordinates are `0..63`. Out-of-range coordinates, malformed colours and unknown verbs are
ignored and leave the canvas untouched.

### Running it

You need four terminals. Stale WALs replay the previous picture, so clear them first.

```bash
go build -o raft_server ./cmd
rm -f raft_log_*.bin raft_state_*.bin
```

Start three nodes, one per terminal. **Give each one a different `--id`** — `--sm pixel` turns
the display on:

```bash
./raft_server start --id 1 --conf cluster.conf --sm pixel   # terminal 1
./raft_server start --id 2 --conf cluster.conf --sm pixel   # terminal 2
./raft_server start --id 3 --conf cluster.conf --sm pixel   # terminal 3
```

Then drive the canvas from a fourth:

```bash
./raft_server paint --conf cluster.conf --pattern bounce --workers 8
```

All three screens fill in with the same picture at the same time. The header shows
`Node / Term / role / leader / commit / applied / transitions / hash`; matching hashes mean
consistent state.

**Worth trying:** kill the leader with Ctrl-C — the remaining two elect a new leader and keep
drawing. Restart the killed node and watch it replay its WAL to catch up with the others.

### Extra `start` flags

| Flag | Default | Description |
|---|---|---|
| `--sm` | `kv` | State machine to run (`kv` / `pixel`) |
| `--display` | `true` | Draw the canvas in the terminal (with `--sm pixel`) |
| `--fps` | `10` | Canvas redraws per second |
| `--log-file` | (none) | Send logs here instead of stdout; required to keep `--debug` while displaying |

### `paint` flags

| Flag | Default | Description |
|---|---|---|
| `--conf` | `cluster.conf` | Path to config file |
| `--pattern` | `sweep` | Paint pattern (`random` / `sweep` / `bounce`) |
| `--workers` | `1` | Number of concurrent workers |
| `--rate` | `200` | Transitions per second across all workers (`0` = unlimited) |
| `--duration` | `0` | How long to paint (`0` = until interrupted) |

The patterns:

- `random` — random pixel, random colour. Pure noise, so any divergence stands out at a glance
- `sweep` — raster scan from top-left to bottom-right, shifting hue on each pass
- `bounce` — a single pixel bouncing around the canvas, leaving a rainbow trail

One worker sends commands synchronously, so its rate is latency-bound (roughly 40/s on a local
three-node cluster). Raise `--workers` to paint faster.

---

## Using as a Library

```go
import "raft"

// Use the built-in KV store
node := raft.New(raft.Config{
    ID:       1,
    ConfPath: "cluster.conf",
}, raft.NewKVStore())
go node.Run()
```

Custom state machine example:

```go
type MembershipSM struct{ members map[int]string }

func (m *MembershipSM) Apply(cmd []byte) []byte {
    // handle ADD_MEMBER / REMOVE_MEMBER
    return nil
}
func (m *MembershipSM) Query(cmd []byte) []byte {
    // return current member list
    return nil
}

node := raft.New(raft.Config{
    ID:       myID,
    ConfPath: "raft.conf",
}, &MembershipSM{members: make(map[int]string)})
go node.Run()
```

---

## Building & Running

### Build the binary

```bash
go build -o raft_server ./cmd
```

### Run a single node

```bash
./raft_server start --id 1 --conf cluster.conf
```

### Available flags

| Flag | Default | Description |
|---|---|---|
| `--id` | (required) | Node ID |
| `--conf` | `cluster.conf` | Path to config file |
| `--write-batch-size` | `128` | Max log entries batched per fsync |
| `--read-batch-size` | `128` | Max reads batched per quorum round |
| `--debug` | `false` | Enable coloured debug logging |
| `--async-log` | `false` | Skip fsync on each write (faster, less durable) |
| `--sm` | `kv` | State machine to run (`kv` / `pixel`); see [Pixel Canvas](#pixel-canvas--seeing-consistency-in-colour) |

---

### Cluster Management via Makefile

The `makefile` automates deployment over SSH.

**Prerequisites:**
1. Password-less SSH access to all IPs in `cluster.conf`.
2. Update `USER` and `PROJECT_DIR` at the top of `makefile`.

**Core Commands:**

| Command | Description |
|---|---|
| `make deploy` | Distribute `cluster.conf` to all nodes |
| `make send-bin` | Cross-compile (Linux/AMD64) and push binary to all nodes |
| `make build` | Build on remote nodes (requires Go installed there) |
| `make start` | Start Raft server on all nodes (logs → `logs/node_<ID>.ans`) |
| `make kill` | Stop Raft server processes on all nodes |
| `make clean` | Remove binaries and logs from nodes |
| `make benchmark` | Sweep workload × batch sizes × worker counts, output CSV |
| `make get-metrics` | Measure disk and network latency of cluster nodes |

**Example workflow:**

```bash
make deploy       # push cluster.conf
make send-bin     # push binary
make start        # start all nodes
make benchmark TYPE=ycsb-a WORKERS="1 4 16" READ_BATCH="1 32" WRITE_BATCH="1 32"
make kill
```

**Manual start (debugging):**

```bash
./raft_server start --id 1 --conf cluster.conf  # terminal 1
./raft_server start --id 2 --conf cluster.conf  # terminal 2
./raft_server start --id 3 --conf cluster.conf  # terminal 3
```

---

## Limitations

1. **Static membership** — cluster size is fixed at startup via `cluster.conf`.
2. **No log compaction** — the log grows indefinitely; no snapshotting.
3. **KV read routing is prefix-based** — commands starting with `GET` go through the quorum-read path; custom state machines that need `Query` must follow the same convention.
4. **No external API** — interaction is via Go RPC (`net/rpc`) only.
