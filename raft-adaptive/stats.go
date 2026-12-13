package raft

import (
	"encoding/json"
	"fmt"
	"net/http"
	"sort"
	"strconv"
	"sync"
	"sync/atomic"
	"time"
)

// runtimeStats holds the counters the batch-size controller reads every second,
// and the write batch size it sets. Counters are cumulative; the controller
// takes differences between two reads.
type runtimeStats struct {
	batch          atomic.Int64 // current write batch size
	batchCh        chan int     // runtime batch-size changes, read by handleClientRequest
	arrivals       atomic.Int64 // requests received by Execute (as leader)
	replies        atomic.Int64 // write requests answered after commit
	batches        atomic.Int64 // batches written to the log
	batchedEntries atomic.Int64 // entries in those batches
	fsyncNs        atomic.Int64 // time spent in log append + fsync
	batcherPending atomic.Int64 // requests in the batch being filled

	latMu sync.Mutex
	lat   []float64 // leader-side latency (ms) of replies since the last read
}

func newRuntimeStats(batch int) *runtimeStats {
	s := &runtimeStats{batchCh: make(chan int, 16)}
	s.batch.Store(int64(batch))
	return s
}

func (s *runtimeStats) recordReply(d time.Duration) {
	s.replies.Add(1)
	s.latMu.Lock()
	s.lat = append(s.lat, float64(d.Microseconds())/1000.0)
	s.latMu.Unlock()
}

func (s *runtimeStats) takeLatencies() []float64 {
	s.latMu.Lock()
	l := s.lat
	s.lat = nil
	s.latMu.Unlock()
	return l
}

func quantile(sorted []float64, q float64) float64 {
	if len(sorted) == 0 {
		return 0
	}
	i := int(q*float64(len(sorted)-1) + 0.5)
	return sorted[i]
}

// StatsSnapshot is the JSON body of GET /stats.
type StatsSnapshot struct {
	UnixMs         int64   `json:"unix_ms"`
	ID             int     `json:"id"`
	IsLeader       bool    `json:"is_leader"`
	Term           int     `json:"term"`
	Batch          int64   `json:"batch"`
	Arrivals       int64   `json:"arrivals"`
	Replies        int64   `json:"replies"`
	Batches        int64   `json:"batches"`
	BatchedEntries int64   `json:"batched_entries"`
	FsyncNs        int64   `json:"fsync_ns"`
	ReqChLen       int     `json:"reqch_len"`
	BatcherPending int64   `json:"batcher_pending"`
	InFlight       int     `json:"in_flight"` // appended, waiting for commit/apply
	QueueLen       int64   `json:"queue_len"` // reqch_len + batcher_pending + in_flight
	LatN           int     `json:"lat_n"`     // leader-side latency since the last read
	LatP50         float64 `json:"lat_p50_ms"`
	LatP99         float64 `json:"lat_p99_ms"`
}

func (r *Raft) snapshot() StatsSnapshot {
	r.mu.RLock()
	isLeader, term, inFlight := r.state == LEADER, r.currentTerm, len(r.pendingResponses)
	r.mu.RUnlock()
	l := r.stats.takeLatencies()
	sort.Float64s(l)
	s := StatsSnapshot{
		UnixMs: time.Now().UnixMilli(), ID: r.me, IsLeader: isLeader, Term: term,
		Batch: r.stats.batch.Load(), Arrivals: r.stats.arrivals.Load(),
		Replies: r.stats.replies.Load(), Batches: r.stats.batches.Load(),
		BatchedEntries: r.stats.batchedEntries.Load(), FsyncNs: r.stats.fsyncNs.Load(),
		ReqChLen: len(r.ReqCh), BatcherPending: r.stats.batcherPending.Load(), InFlight: inFlight,
		LatN: len(l), LatP50: quantile(l, 0.50), LatP99: quantile(l, 0.99),
	}
	s.QueueLen = int64(s.ReqChLen) + s.BatcherPending + int64(s.InFlight)
	return s
}

// SetWriteBatchSize changes the write batch size while the node runs.
func (r *Raft) SetWriteBatchSize(b int) {
	if b < 1 {
		b = 1
	}
	r.stats.batch.Store(int64(b))
	r.stats.batchCh <- b
}

// serveStatsHTTP exposes GET /stats and GET /batch?b=N for the batch-size controller.
func (r *Raft) serveStatsHTTP(port int) {
	mux := http.NewServeMux()
	mux.HandleFunc("/stats", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(r.snapshot())
	})
	mux.HandleFunc("/batch", func(w http.ResponseWriter, req *http.Request) {
		b, err := strconv.Atoi(req.URL.Query().Get("b"))
		if err != nil || b < 1 {
			http.Error(w, "need b >= 1", http.StatusBadRequest)
			return
		}
		r.SetWriteBatchSize(b)
		fmt.Fprintf(w, "%d\n", b)
	})
	if err := http.ListenAndServe(fmt.Sprintf(":%d", port), mux); err != nil {
		fmt.Printf("stats http: %v\n", err)
	}
}
